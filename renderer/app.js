"use strict";

const els = {
  folder: document.getElementById("folder"),
  recursive: document.getElementById("recursive"),
  interval: document.getElementById("interval"),
  threshold: document.getElementById("threshold"),
  matchRatio: document.getElementById("match-ratio"),
  jobs: document.getElementById("jobs"),
  noCoarse: document.getElementById("no-coarse"),
  btnBrowse: document.getElementById("btn-browse"),
  btnScan: document.getElementById("btn-scan"),
  btnCancel: document.getElementById("btn-cancel"),
  btnSelectCandidates: document.getElementById("btn-select-candidates"),
  btnDelete: document.getElementById("btn-delete"),
  statusText: document.getElementById("status-text"),
  progressCount: document.getElementById("progress-count"),
  progressBar: document.getElementById("progress-bar"),
  progressTrack: document.querySelector(".progress-track"),
  log: document.getElementById("log"),
  summary: document.getElementById("summary"),
  groups: document.getElementById("groups"),
  dialog: document.getElementById("confirm-dialog"),
  confirmMessage: document.getElementById("confirm-message"),
  confirmList: document.getElementById("confirm-list"),
};

/** @type {Map<string, HTMLInputElement>} */
const checkboxByPath = new Map();
let scanning = false;
let lastResult = null;

function formatSize(nbytes) {
  const units = ["B", "KB", "MB", "GB", "TB"];
  let size = Number(nbytes) || 0;
  for (const unit of units) {
    if (size < 1024 || unit === units[units.length - 1]) {
      return unit === "B" ? `${Math.round(size)} ${unit}` : `${size.toFixed(1)} ${unit}`;
    }
    size /= 1024;
  }
  return `${nbytes} B`;
}

function formatDuration(seconds) {
  const s = Number(seconds) || 0;
  if (s <= 0) return "?";
  const total = Math.round(s);
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const sec = total % 60;
  if (h) return `${h}:${String(m).padStart(2, "0")}:${String(sec).padStart(2, "0")}`;
  return `${m}:${String(sec).padStart(2, "0")}`;
}

function formatBitrate(bps) {
  const n = Number(bps) || 0;
  if (n <= 0) return "?";
  return `${(n / 1_000_000).toFixed(2)} Mbps`;
}

function setProgress(current, total, message) {
  const pct = total > 0 ? Math.min(100, Math.round((current / total) * 100)) : 0;
  els.progressBar.style.width = `${pct}%`;
  els.progressTrack.setAttribute("aria-valuenow", String(pct));
  if (message) els.statusText.textContent = message;
  els.progressCount.textContent = total > 0 ? `${current} / ${total}` : "";
}

function appendLog(message) {
  els.log.hidden = false;
  els.log.textContent += `${message}\n`;
  els.log.scrollTop = els.log.scrollHeight;
}

function setScanning(active) {
  scanning = active;
  els.btnScan.disabled = active;
  els.btnCancel.disabled = !active;
  els.btnBrowse.disabled = active;
}

function selectedCandidatePaths() {
  const paths = [];
  for (const [filePath, input] of checkboxByPath.entries()) {
    if (input.checked && !input.disabled) paths.push(filePath);
  }
  return paths;
}

function updateDeleteButton() {
  const n = selectedCandidatePaths().length;
  els.btnDelete.disabled = n === 0;
  els.btnDelete.textContent = n > 0 ? `選択を削除… (${n})` : "選択を削除…";
}

function renderGroups(result) {
  lastResult = result;
  checkboxByPath.clear();
  els.groups.innerHTML = "";

  const groups = (result && result.duplicate_groups) || [];
  const videoCount = result ? result.video_count : 0;

  if (!groups.length) {
    els.summary.textContent = result
      ? `解析動画 ${videoCount} 本。重複グループは見つかりませんでした。`
      : "まだスキャンしていません。";
    els.btnSelectCandidates.disabled = true;
    updateDeleteButton();
    return;
  }

  els.summary.textContent = `解析動画 ${videoCount} 本 / 重複グループ ${groups.length} 件。★ KEEP 以外が削除候補です（確認なしでは削除しません）。`;
  els.btnSelectCandidates.disabled = false;

  groups.forEach((group, index) => {
    const section = document.createElement("section");
    section.className = "group";

    const title = document.createElement("h3");
    title.className = "group-title";
    title.textContent = `グループ ${index + 1}（${group.count || (group.files || []).length} ファイル）`;
    section.appendChild(title);

    for (const file of group.files || []) {
      const keep = Boolean(file.keep) || file.recommendation === "keep";
      const row = document.createElement("div");
      row.className = `file-row${keep ? " keep" : ""}`;

      const check = document.createElement("input");
      check.type = "checkbox";
      check.disabled = keep;
      check.title = keep ? "★ KEEP は削除対象にできません" : "削除候補として選択";
      check.addEventListener("change", updateDeleteButton);
      checkboxByPath.set(file.path, check);

      const badge = document.createElement("span");
      badge.className = `badge ${keep ? "keep" : "candidate"}`;
      badge.textContent = keep ? "★ KEEP" : "delete候補";

      const pathWrap = document.createElement("div");
      const pathBtn = document.createElement("button");
      pathBtn.type = "button";
      pathBtn.className = "path path-btn";
      pathBtn.textContent = file.path;
      pathBtn.title = "フォルダで表示";
      pathBtn.addEventListener("click", () => window.vdf.showInFolder(file.path));
      pathWrap.appendChild(pathBtn);

      const meta = document.createElement("div");
      meta.className = "meta";
      meta.textContent = [
        file.width && file.height ? `${file.width}x${file.height}` : "unknown",
        formatDuration(file.duration),
        formatSize(file.size_bytes),
        formatBitrate(file.bitrate),
      ].join(" · ");

      row.append(check, badge, pathWrap, meta);
      section.appendChild(row);
    }

    els.groups.appendChild(section);
  });

  updateDeleteButton();
}

els.btnBrowse.addEventListener("click", async () => {
  const folder = await window.vdf.selectFolder();
  if (folder) els.folder.value = folder;
});

els.btnScan.addEventListener("click", async () => {
  const folder = els.folder.value.trim();
  if (!folder) {
    els.statusText.textContent = "フォルダを選択してください";
    return;
  }

  els.log.textContent = "";
  els.log.hidden = true;
  setProgress(0, 0, "スキャン開始…");
  setScanning(true);
  els.groups.innerHTML = "";
  els.summary.textContent = "スキャン中…";
  els.btnSelectCandidates.disabled = true;
  updateDeleteButton();

  const jobsRaw = els.jobs.value.trim();
  const res = await window.vdf.startScan({
    folder,
    recursive: els.recursive.checked,
    intervalMinutes: Number(els.interval.value),
    threshold: Number(els.threshold.value),
    matchRatio: Number(els.matchRatio.value),
    jobs: jobsRaw === "" ? "" : Number(jobsRaw),
    noCoarse: els.noCoarse.checked,
  });

  if (!res.ok) {
    setScanning(false);
    els.statusText.textContent = res.error || "開始に失敗しました";
  }
});

els.btnCancel.addEventListener("click", async () => {
  await window.vdf.cancelScan();
});

els.btnSelectCandidates.addEventListener("click", () => {
  for (const [, input] of checkboxByPath.entries()) {
    if (!input.disabled) input.checked = true;
  }
  updateDeleteButton();
});

els.btnDelete.addEventListener("click", () => {
  const paths = selectedCandidatePaths();
  if (!paths.length) return;

  els.confirmMessage.textContent = `次の ${paths.length} 件を削除しますか？`;
  els.confirmList.innerHTML = "";
  for (const p of paths) {
    const li = document.createElement("li");
    li.textContent = p;
    els.confirmList.appendChild(li);
  }
  els.dialog.showModal();
});

els.dialog.addEventListener("close", async () => {
  if (els.dialog.returnValue !== "confirm") return;
  const paths = selectedCandidatePaths();
  if (!paths.length) return;

  const result = await window.vdf.deleteFiles(paths);
  if (result.deleted && result.deleted.length && lastResult) {
    const deletedSet = new Set(result.deleted);
    lastResult.duplicate_groups = (lastResult.duplicate_groups || [])
      .map((g) => ({
        ...g,
        files: (g.files || []).filter((f) => !deletedSet.has(f.path)),
      }))
      .map((g) => ({ ...g, count: (g.files || []).length }))
      .filter((g) => (g.files || []).length >= 2);
    renderGroups(lastResult);
  }

  if (result.failed && result.failed.length) {
    appendLog(`削除失敗: ${result.failed.map((f) => `${f.path} (${f.error})`).join(", ")}`);
    els.statusText.textContent = `一部削除に失敗しました（成功 ${result.deleted.length} / 失敗 ${result.failed.length}）`;
  } else {
    els.statusText.textContent = `${result.deleted.length} 件を削除しました`;
  }
});

const PHASE_LABELS = {
  listing: "一覧",
  probing: "メタデータ",
  coarse: "粗い先出し",
  coarse_compare: "候補抽出",
  dense: "密確認",
  analyzing: "解析",
  comparing: "比較",
};

window.vdf.onProgress((data) => {
  const current = Number(data.current) || 0;
  const total = Number(data.total) || 0;
  const phase = data.phase ? PHASE_LABELS[data.phase] || data.phase : "";
  const base = data.message || "処理中…";
  const message = phase ? `[${phase}] ${base}` : base;
  setProgress(current, total, message);
});

window.vdf.onLog((data) => {
  if (data && data.message) appendLog(data.message);
});

window.vdf.onDone((data) => {
  setScanning(false);
  if (data.cancelled) {
    setProgress(0, 0, "キャンセルしました");
    els.summary.textContent = "スキャンはキャンセルされました。";
    return;
  }
  if (!data.ok) {
    setProgress(0, 0, "エラー");
    els.summary.textContent = data.error || "スキャンに失敗しました";
    appendLog(data.error || "unknown error");
    return;
  }
  setProgress(100, 100, "完了");
  renderGroups(data.result);
});
