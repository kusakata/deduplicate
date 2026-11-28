"use strict";

const I18n = window.VdfI18n;
let locale = I18n.detectLocale();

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
  langEn: document.getElementById("lang-en"),
  langJa: document.getElementById("lang-ja"),
};

/** @type {Map<string, HTMLInputElement>} */
const checkboxByPath = new Map();
let scanning = false;
let lastResult = null;

function t(key, vars) {
  return I18n.t(locale, key, vars);
}

function applyStaticI18n() {
  document.documentElement.lang = locale === "ja" ? "ja" : "en";
  document.title = t("appTitle");

  document.querySelectorAll("[data-i18n]").forEach((el) => {
    const key = el.getAttribute("data-i18n");
    if (key) el.textContent = t(key);
  });
  document.querySelectorAll("[data-i18n-placeholder]").forEach((el) => {
    const key = el.getAttribute("data-i18n-placeholder");
    if (key) el.setAttribute("placeholder", t(key));
  });
  document.querySelectorAll("[data-i18n-aria]").forEach((el) => {
    const key = el.getAttribute("data-i18n-aria");
    if (key) el.setAttribute("aria-label", t(key));
  });

  const langGroup = document.querySelector(".lang-switch");
  if (langGroup) langGroup.setAttribute("aria-label", t("langLabel"));

  if (els.langEn) els.langEn.setAttribute("aria-pressed", locale === "en" ? "true" : "false");
  if (els.langJa) els.langJa.setAttribute("aria-pressed", locale === "ja" ? "true" : "false");
  if (els.langEn) els.langEn.classList.toggle("active", locale === "en");
  if (els.langJa) els.langJa.classList.toggle("active", locale === "ja");

  if (!scanning && els.statusText.dataset.dynamic !== "1") {
    els.statusText.textContent = t("statusIdle");
  }

  updateDeleteButton();
  if (lastResult) {
    renderGroups(lastResult);
  } else if (!scanning) {
    els.summary.textContent = t("summaryIdle");
  }

  if (window.vdf && window.vdf.setLocale) {
    window.vdf.setLocale(locale);
  }
}

function setLocale(next) {
  const normalized = I18n.normalizeLocale(next);
  if (!I18n.SUPPORTED.includes(normalized)) return;
  locale = normalized;
  try {
    localStorage.setItem("vdf.locale", locale);
  } catch {
    // ignore
  }
  applyStaticI18n();
}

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
  if (message) {
    els.statusText.dataset.dynamic = "1";
    els.statusText.textContent = message;
  }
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
  els.btnDelete.textContent = n > 0 ? t("deleteSelectedN", { n }) : t("deleteSelected");
}

function renderGroups(result) {
  lastResult = result;
  checkboxByPath.clear();
  els.groups.innerHTML = "";

  const groups = (result && result.duplicate_groups) || [];
  const videoCount = result ? result.video_count : 0;

  if (!groups.length) {
    els.summary.textContent = result
      ? t("summaryNone", { videos: videoCount })
      : t("summaryIdle");
    els.btnSelectCandidates.disabled = true;
    updateDeleteButton();
    return;
  }

  els.summary.textContent = t("summaryFound", {
    videos: videoCount,
    groups: groups.length,
  });
  els.btnSelectCandidates.disabled = false;

  groups.forEach((group, index) => {
    const section = document.createElement("section");
    section.className = "group";

    const title = document.createElement("h3");
    title.className = "group-title";
    title.textContent = t("groupTitle", {
      n: index + 1,
      count: group.count || (group.files || []).length,
    });
    section.appendChild(title);

    for (const file of group.files || []) {
      const keep = Boolean(file.keep) || file.recommendation === "keep";
      const row = document.createElement("div");
      row.className = `file-row${keep ? " keep" : ""}`;

      const check = document.createElement("input");
      check.type = "checkbox";
      check.disabled = keep;
      check.title = keep ? t("keepDisabledTitle") : t("candidateSelectTitle");
      check.addEventListener("change", updateDeleteButton);
      checkboxByPath.set(file.path, check);

      const badge = document.createElement("span");
      badge.className = `badge ${keep ? "keep" : "candidate"}`;
      badge.textContent = keep ? t("badgeKeep") : t("badgeCandidate");

      const pathWrap = document.createElement("div");
      const pathBtn = document.createElement("button");
      pathBtn.type = "button";
      pathBtn.className = "path path-btn";
      pathBtn.textContent = file.path;
      pathBtn.title = t("showInFolder");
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

els.langEn.addEventListener("click", () => setLocale("en"));
els.langJa.addEventListener("click", () => setLocale("ja"));

els.btnBrowse.addEventListener("click", async () => {
  const folder = await window.vdf.selectFolder();
  if (folder) els.folder.value = folder;
});

els.btnScan.addEventListener("click", async () => {
  const folder = els.folder.value.trim();
  if (!folder) {
    els.statusText.dataset.dynamic = "1";
    els.statusText.textContent = t("needFolder");
    return;
  }

  els.log.textContent = "";
  els.log.hidden = true;
  setProgress(0, 0, t("scanStarting"));
  setScanning(true);
  els.groups.innerHTML = "";
  els.summary.textContent = t("summaryScanning");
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
    els.statusText.dataset.dynamic = "1";
    els.statusText.textContent = res.error || t("startFailed");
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

  els.confirmMessage.textContent = t("confirmMessage", { n: paths.length });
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
    appendLog(
      t("deleteFailedLog", {
        detail: result.failed.map((f) => `${f.path} (${f.error})`).join(", "),
      })
    );
    els.statusText.dataset.dynamic = "1";
    els.statusText.textContent = t("deletedPartial", {
      ok: result.deleted.length,
      fail: result.failed.length,
    });
  } else {
    els.statusText.dataset.dynamic = "1";
    els.statusText.textContent = t("deletedOk", { n: result.deleted.length });
  }
});

const PHASE_KEYS = {
  listing: "phaseListing",
  probing: "phaseProbing",
  coarse: "phaseCoarse",
  coarse_compare: "phaseCoarseCompare",
  dense: "phaseDense",
  analyzing: "phaseAnalyzing",
  comparing: "phaseComparing",
};

window.vdf.onProgress((data) => {
  const current = Number(data.current) || 0;
  const total = Number(data.total) || 0;
  const phaseKey = data.phase ? PHASE_KEYS[data.phase] : null;
  const phase = phaseKey ? t(phaseKey) : data.phase || "";
  const base = data.message || t("processing");
  const message = phase ? `[${phase}] ${base}` : base;
  setProgress(current, total, message);
});

window.vdf.onLog((data) => {
  if (data && data.message) appendLog(data.message);
});

window.vdf.onDone((data) => {
  setScanning(false);
  if (data.cancelled) {
    setProgress(0, 0, t("cancelled"));
    els.summary.textContent = t("summaryCancelled");
    return;
  }
  if (!data.ok) {
    setProgress(0, 0, t("error"));
    els.summary.textContent = data.error || t("scanFailed");
    appendLog(data.error || "unknown error");
    return;
  }
  setProgress(100, 100, t("done"));
  renderGroups(data.result);
});

applyStaticI18n();
