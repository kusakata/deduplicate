"use strict";

const { app, BrowserWindow, dialog, ipcMain, shell } = require("electron");
const path = require("path");
const fs = require("fs");
const { spawn } = require("child_process");

const ROOT = path.join(__dirname, "..");
const SCRIPT = path.join(ROOT, "video-duplicate-finder.py");

/** @type {BrowserWindow | null} */
let mainWindow = null;
/** @type {import('child_process').ChildProcess | null} */
let scanProcess = null;

function resolvePython() {
  const isWin = process.platform === "win32";
  const venvPython = path.join(
    ROOT,
    ".venv",
    isWin ? "Scripts" : "bin",
    isWin ? "python.exe" : "python"
  );
  if (fs.existsSync(venvPython)) {
    return venvPython;
  }
  return isWin ? "python" : "python3";
}

function createWindow() {
  mainWindow = new BrowserWindow({
    width: 1100,
    height: 780,
    minWidth: 820,
    minHeight: 560,
    title: "動画重複ファインダー",
    backgroundColor: "#1a1d23",
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });

  mainWindow.loadFile(path.join(ROOT, "renderer", "index.html"));

  mainWindow.on("closed", () => {
    mainWindow = null;
    if (scanProcess) {
      scanProcess.kill("SIGTERM");
      scanProcess = null;
    }
  });
}

function send(channel, payload) {
  if (mainWindow && !mainWindow.isDestroyed()) {
    mainWindow.webContents.send(channel, payload);
  }
}

ipcMain.handle("dialog:selectFolder", async () => {
  const result = await dialog.showOpenDialog(mainWindow, {
    properties: ["openDirectory"],
    title: "調査するフォルダを選択",
  });
  if (result.canceled || !result.filePaths.length) {
    return null;
  }
  return result.filePaths[0];
});

ipcMain.handle("shell:showItem", async (_event, filePath) => {
  if (typeof filePath !== "string" || !filePath) {
    return { ok: false, error: "パスが不正です" };
  }
  shell.showItemInFolder(filePath);
  return { ok: true };
});

ipcMain.handle("scan:start", async (_event, options) => {
  if (scanProcess) {
    return { ok: false, error: "すでにスキャン中です" };
  }
  if (!options || typeof options.folder !== "string" || !options.folder) {
    return { ok: false, error: "フォルダを指定してください" };
  }
  if (!fs.existsSync(SCRIPT)) {
    return { ok: false, error: `スクリプトが見つかりません: ${SCRIPT}` };
  }

  const args = [SCRIPT, options.folder, "--json"];
  if (options.recursive) {
    args.push("--recursive");
  }
  if (options.intervalMinutes != null && options.intervalMinutes !== "") {
    args.push("--interval-minutes", String(options.intervalMinutes));
  }
  if (options.threshold != null && options.threshold !== "") {
    args.push("--threshold", String(options.threshold));
  }
  if (options.matchRatio != null && options.matchRatio !== "") {
    args.push("--match-ratio", String(options.matchRatio));
  }
  if (options.jobs != null && options.jobs !== "") {
    args.push("--jobs", String(options.jobs));
  }
  if (options.noCoarse) {
    args.push("--no-coarse");
  }

  const python = resolvePython();
  let stdout = "";
  let stderr = "";

  try {
    scanProcess = spawn(python, args, {
      cwd: ROOT,
      env: { ...process.env, PYTHONUNBUFFERED: "1" },
    });
  } catch (err) {
    scanProcess = null;
    return { ok: false, error: String(err && err.message ? err.message : err) };
  }

  scanProcess.stdout.setEncoding("utf8");
  scanProcess.stderr.setEncoding("utf8");

  scanProcess.stdout.on("data", (chunk) => {
    stdout += chunk;
  });

  scanProcess.stderr.on("data", (chunk) => {
    stderr += chunk;
    const lines = chunk.split(/\r?\n/).filter(Boolean);
    for (const line of lines) {
      try {
        const msg = JSON.parse(line);
        if (msg && msg.type === "progress") {
          send("scan:progress", msg);
          continue;
        }
      } catch {
        // non-JSON warning / log line
      }
      send("scan:log", { level: "warn", message: line });
    }
  });

  scanProcess.on("error", (err) => {
    scanProcess = null;
    send("scan:done", {
      ok: false,
      error: `Python の起動に失敗しました (${python}): ${err.message}`,
    });
  });

  scanProcess.on("close", (code) => {
    scanProcess = null;
    if (code !== 0) {
      const detail = (stderr || stdout || "").trim();
      send("scan:done", {
        ok: false,
        error: detail || `スキャンが終了コード ${code} で失敗しました`,
        exitCode: code,
      });
      return;
    }
    try {
      const payload = JSON.parse(stdout);
      send("scan:done", { ok: true, result: payload });
    } catch (err) {
      send("scan:done", {
        ok: false,
        error: `結果 JSON の解析に失敗しました: ${err.message}`,
        raw: stdout.slice(0, 2000),
      });
    }
  });

  return { ok: true, python, args };
});

ipcMain.handle("scan:cancel", async () => {
  if (!scanProcess) {
    return { ok: false, error: "実行中のスキャンはありません" };
  }
  scanProcess.kill("SIGTERM");
  scanProcess = null;
  send("scan:done", { ok: false, error: "スキャンをキャンセルしました", cancelled: true });
  return { ok: true };
});

ipcMain.handle("files:delete", async (_event, paths) => {
  if (!Array.isArray(paths) || paths.length === 0) {
    return { ok: false, error: "削除対象がありません", deleted: [], failed: [] };
  }

  const deleted = [];
  const failed = [];
  for (const filePath of paths) {
    if (typeof filePath !== "string" || !filePath) {
      failed.push({ path: filePath, error: "不正なパス" });
      continue;
    }
    try {
      await fs.promises.unlink(filePath);
      deleted.push(filePath);
    } catch (err) {
      failed.push({ path: filePath, error: err.message || String(err) });
    }
  }
  return { ok: failed.length === 0, deleted, failed };
});

app.whenReady().then(() => {
  createWindow();
  app.on("activate", () => {
    if (BrowserWindow.getAllWindows().length === 0) {
      createWindow();
    }
  });
});

app.on("window-all-closed", () => {
  if (process.platform !== "darwin") {
    app.quit();
  }
});
