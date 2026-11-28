"use strict";

/**
 * Shared EN/JA strings for renderer and Electron main process.
 * UMD-style so it works via <script> and require().
 */
(function (root, factory) {
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    root.VdfI18n = factory();
  }
})(typeof self !== "undefined" ? self : this, function () {
  const STRINGS = {
    en: {
      appTitle: "Video Duplicate Finder",
      heroTitle: "Video Duplicate Finder",
      heroLede:
        "Find visual duplicates and recommend the higher-resolution file as ★ KEEP. Report-only by default; delete only after confirmation.",
      langLabel: "Language",
      langEn: "English",
      langJa: "日本語",
      controlsAria: "Scan settings",
      folderLabel: "Target folder",
      folderPlaceholder: "Select a folder",
      browse: "Browse…",
      recursive: "Search subfolders recursively",
      interval: "Sample interval (minutes)",
      threshold: "Similarity threshold (Hamming)",
      matchRatio: "Match ratio (0–1)",
      jobs: "Parallel jobs",
      jobsPlaceholder: "CPU count",
      noCoarse: "Disable coarse pre-filter (dense only)",
      scanStart: "Start scan",
      cancel: "Cancel",
      statusIdle: "Idle",
      resultsAria: "Results",
      groupsHeading: "Duplicate groups",
      selectCandidates: "Select delete candidates",
      deleteSelected: "Delete selected…",
      deleteSelectedN: "Delete selected… ({n})",
      summaryIdle: "No scan yet.",
      summaryNone: "Analyzed {videos} video(s). No duplicate groups found.",
      summaryFound:
        "Analyzed {videos} video(s) / {groups} duplicate group(s). Non-★ KEEP files are delete candidates (nothing is deleted without confirmation).",
      summaryScanning: "Scanning…",
      summaryCancelled: "Scan was cancelled.",
      groupTitle: "Group {n} ({count} files)",
      badgeKeep: "★ KEEP",
      badgeCandidate: "delete candidate",
      keepDisabledTitle: "★ KEEP cannot be selected for deletion",
      candidateSelectTitle: "Select as delete candidate",
      showInFolder: "Reveal in folder",
      confirmTitle: "Confirm file deletion",
      confirmMessage: "Delete the following {n} file(s)?",
      confirmWarn:
        "This cannot be undone. ★ KEEP files cannot be deleted from this dialog.",
      confirmCancel: "Cancel",
      confirmDelete: "Delete",
      needFolder: "Please select a folder",
      scanStarting: "Starting scan…",
      startFailed: "Failed to start",
      cancelled: "Cancelled",
      error: "Error",
      scanFailed: "Scan failed",
      done: "Done",
      deletedOk: "Deleted {n} file(s)",
      deletedPartial: "Some deletions failed (ok {ok} / failed {fail})",
      deleteFailedLog: "Delete failed: {detail}",
      processing: "Working…",
      phaseListing: "Listing",
      phaseProbing: "Metadata",
      phaseCoarse: "Coarse filter",
      phaseCoarseCompare: "Candidates",
      phaseDense: "Dense check",
      phaseAnalyzing: "Analyzing",
      phaseComparing: "Comparing",
      selectFolderDialog: "Select a folder to scan",
      badPath: "Invalid path",
      alreadyScanning: "A scan is already running",
      folderRequired: "Please specify a folder",
      scriptMissing: "Script not found: {path}",
      pythonSpawnFailed: "Failed to start Python ({python}): {message}",
      scanExitFailed: "Scan failed with exit code {code}",
      jsonParseFailed: "Failed to parse result JSON: {message}",
      noActiveScan: "No scan is running",
      scanCancelledMsg: "Scan cancelled",
      nothingToDelete: "Nothing to delete",
      badPathItem: "Invalid path",
    },
    ja: {
      appTitle: "動画重複ファインダー",
      heroTitle: "動画重複ファインダー",
      heroLede:
        "見た目の類似度で重複を検出し、解像度の高いファイルを ★ KEEP として推奨します。既定ではレポートのみで、削除は確認後のみ実行します。",
      langLabel: "言語",
      langEn: "English",
      langJa: "日本語",
      controlsAria: "スキャン設定",
      folderLabel: "対象フォルダ",
      folderPlaceholder: "フォルダを選択してください",
      browse: "参照…",
      recursive: "サブフォルダも再帰検索",
      interval: "抽出間隔（分）",
      threshold: "類似しきい値（Hamming）",
      matchRatio: "一致割合（0–1）",
      jobs: "並列数（jobs）",
      jobsPlaceholder: "CPU数",
      noCoarse: "粗い先出しを無効（密抽出のみ）",
      scanStart: "スキャン開始",
      cancel: "キャンセル",
      statusIdle: "待機中",
      resultsAria: "結果",
      groupsHeading: "重複グループ",
      selectCandidates: "削除候補を選択",
      deleteSelected: "選択を削除…",
      deleteSelectedN: "選択を削除… ({n})",
      summaryIdle: "まだスキャンしていません。",
      summaryNone: "解析動画 {videos} 本。重複グループは見つかりませんでした。",
      summaryFound:
        "解析動画 {videos} 本 / 重複グループ {groups} 件。★ KEEP 以外が削除候補です（確認なしでは削除しません）。",
      summaryScanning: "スキャン中…",
      summaryCancelled: "スキャンはキャンセルされました。",
      groupTitle: "グループ {n}（{count} ファイル）",
      badgeKeep: "★ KEEP",
      badgeCandidate: "delete候補",
      keepDisabledTitle: "★ KEEP は削除対象にできません",
      candidateSelectTitle: "削除候補として選択",
      showInFolder: "フォルダで表示",
      confirmTitle: "ファイル削除の確認",
      confirmMessage: "次の {n} 件を削除しますか？",
      confirmWarn:
        "この操作は取り消せません。★ KEEP のファイルは削除対象にできません。",
      confirmCancel: "キャンセル",
      confirmDelete: "削除する",
      needFolder: "フォルダを選択してください",
      scanStarting: "スキャン開始…",
      startFailed: "開始に失敗しました",
      cancelled: "キャンセルしました",
      error: "エラー",
      scanFailed: "スキャンに失敗しました",
      done: "完了",
      deletedOk: "{n} 件を削除しました",
      deletedPartial: "一部削除に失敗しました（成功 {ok} / 失敗 {fail}）",
      deleteFailedLog: "削除失敗: {detail}",
      processing: "処理中…",
      phaseListing: "一覧",
      phaseProbing: "メタデータ",
      phaseCoarse: "粗い先出し",
      phaseCoarseCompare: "候補抽出",
      phaseDense: "密確認",
      phaseAnalyzing: "解析",
      phaseComparing: "比較",
      selectFolderDialog: "調査するフォルダを選択",
      badPath: "パスが不正です",
      alreadyScanning: "すでにスキャン中です",
      folderRequired: "フォルダを指定してください",
      scriptMissing: "スクリプトが見つかりません: {path}",
      pythonSpawnFailed: "Python の起動に失敗しました ({python}): {message}",
      scanExitFailed: "スキャンが終了コード {code} で失敗しました",
      jsonParseFailed: "結果 JSON の解析に失敗しました: {message}",
      noActiveScan: "実行中のスキャンはありません",
      scanCancelledMsg: "スキャンをキャンセルしました",
      nothingToDelete: "削除対象がありません",
      badPathItem: "不正なパス",
    },
  };

  const SUPPORTED = ["en", "ja"];

  function normalizeLocale(raw) {
    if (!raw || typeof raw !== "string") return "en";
    const lower = raw.toLowerCase().replace(/_/g, "-");
    if (lower.startsWith("ja")) return "ja";
    if (lower.startsWith("en")) return "en";
    return "en";
  }

  function detectLocale() {
    try {
      if (typeof localStorage !== "undefined") {
        const saved = localStorage.getItem("vdf.locale");
        if (saved && SUPPORTED.includes(saved)) return saved;
      }
    } catch {
      // ignore
    }
    const candidates = [];
    if (typeof navigator !== "undefined") {
      if (Array.isArray(navigator.languages)) candidates.push(...navigator.languages);
      if (navigator.language) candidates.push(navigator.language);
    }
    for (const c of candidates) {
      const n = normalizeLocale(c);
      if (SUPPORTED.includes(n)) return n;
    }
    return "en";
  }

  function format(template, vars) {
    if (!template) return "";
    return String(template).replace(/\{(\w+)\}/g, (_, key) => {
      if (vars && Object.prototype.hasOwnProperty.call(vars, key)) {
        return String(vars[key]);
      }
      return "";
    });
  }

  function t(locale, key, vars) {
    const lang = SUPPORTED.includes(locale) ? locale : "en";
    const table = STRINGS[lang] || STRINGS.en;
    const fallback = STRINGS.en[key] || key;
    return format(table[key] || fallback, vars);
  }

  return {
    STRINGS,
    SUPPORTED,
    normalizeLocale,
    detectLocale,
    format,
    t,
  };
});
