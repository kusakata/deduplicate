#!/usr/bin/env python3
"""
Video Duplicate Finder
----------------------
Find visually duplicate videos in a folder using perceptual hashes of
sampled frames (works across different resolutions/codecs). Never deletes
files — only reports groups and marks the recommended keep file.

Speed path (default):
  1) Parallel probe + coarse mid-early hashes across videos (--jobs)
  2) Candidate pairs from coarse matches (recall-oriented threshold)
  3) Dense interval sampling + strict match-ratio only for candidates
     (low-info frames dropped; duration gate; no grouping on coarse alone)
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable, Iterable, TypeVar

try:
    import imagehash
    from PIL import Image
except ImportError:
    print(
        "依存パッケージが不足しています。次を実行してください:\n"
        "  pip install -r requirements.txt",
        file=sys.stderr,
    )
    sys.exit(1)

try:
    from tabulate import tabulate
except ImportError:
    tabulate = None  # type: ignore

VIDEO_EXTENSIONS = {
    ".mp4",
    ".mkv",
    ".avi",
    ".mov",
    ".webm",
    ".m4v",
    ".wmv",
    ".flv",
    ".mpeg",
    ".mpg",
    ".m2ts",
    ".ts",
    ".3gp",
    ".ogv",
}

# Defaults: tighter than early releases to cut false mega-groups from weak edges /
# black-frame collisions, while still catching same-content re-encodes.
DEFAULT_THRESHOLD = 6  # was 10
DEFAULT_MATCH_RATIO = 0.7  # was 0.5
DEFAULT_DURATION_TOLERANCE = 0.20  # skip pairs whose durations differ by more than this fraction
COARSE_THRESHOLD_SLACK = 4  # coarse stage is recall-oriented: threshold + slack
MIN_MATCHING_FRAMES = 2  # require ≥2 agreeing timestamps when enough samples exist
# Low-information frames (near-black / flat) hash almost identically across unrelated clips
NEAR_BLACK_MEAN = 18.0
LOW_VARIANCE_STD = 12.0
NEAR_WHITE_MEAN = 237.0

T = TypeVar("T")
R = TypeVar("R")


@dataclass
class VideoInfo:
    path: str
    duration: float  # seconds
    width: int
    height: int
    bitrate: int  # bits per second (0 if unknown)
    size_bytes: int
    frame_hashes: list[str] = field(default_factory=list)
    coarse_hashes: list[str] = field(default_factory=list)

    @property
    def pixels(self) -> int:
        return self.width * self.height

    @property
    def resolution_label(self) -> str:
        if self.width and self.height:
            return f"{self.width}x{self.height}"
        return "unknown"


def require_ffmpeg() -> None:
    missing = [name for name in ("ffmpeg", "ffprobe") if shutil.which(name) is None]
    if missing:
        print(
            f"エラー: {', '.join(missing)} が見つかりません。"
            "ffmpeg をインストールして PATH に追加してください。",
            file=sys.stderr,
        )
        sys.exit(1)


def default_jobs() -> int:
    return max(1, os.cpu_count() or 4)


def list_videos(folder: Path, recursive: bool) -> list[Path]:
    if not folder.is_dir():
        raise FileNotFoundError(f"フォルダが存在しません: {folder}")
    if recursive:
        files = [p for p in folder.rglob("*") if p.is_file()]
    else:
        files = [p for p in folder.iterdir() if p.is_file()]
    videos = sorted(
        (p.resolve() for p in files if p.suffix.lower() in VIDEO_EXTENSIONS),
        key=lambda p: str(p).lower(),
    )
    return videos


def ffprobe_json(path: Path) -> dict:
    cmd = [
        "ffprobe",
        "-v",
        "quiet",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(path),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "ffprobe failed")
    return json.loads(result.stdout or "{}")


def probe_video(path: Path) -> VideoInfo:
    data = ffprobe_json(path)
    fmt = data.get("format") or {}
    duration = float(fmt.get("duration") or 0.0)
    bitrate = int(float(fmt.get("bit_rate") or 0))
    size_bytes = int(fmt.get("size") or path.stat().st_size)

    width = height = 0
    for stream in data.get("streams") or []:
        if stream.get("codec_type") == "video":
            width = int(stream.get("width") or 0)
            height = int(stream.get("height") or 0)
            # Prefer stream bitrate when format bitrate is missing
            if not bitrate and stream.get("bit_rate"):
                bitrate = int(float(stream["bit_rate"]))
            break

    return VideoInfo(
        path=str(path),
        duration=duration,
        width=width,
        height=height,
        bitrate=bitrate,
        size_bytes=size_bytes,
    )


def sample_timestamps(duration: float, interval_minutes: float) -> list[float]:
    """Pick timestamps spaced by interval; always at least a few for short clips."""
    if duration <= 0:
        return [0.0]

    interval = max(interval_minutes, 0.01) * 60.0  # seconds
    # Stay a little before EOF so ffmpeg can still decode a frame
    end_pad = min(0.5, max(0.05, duration * 0.02))
    late = max(0.0, duration - end_pad)

    # Short video: start / middle / near end
    if duration < interval:
        points = [0.0, duration * 0.5, late]
        seen: set[float] = set()
        out: list[float] = []
        for t in points:
            key = round(t, 3)
            if key not in seen:
                seen.add(key)
                out.append(min(t, late))
        return out

    timestamps: list[float] = []
    t = 0.0
    while t < late:
        timestamps.append(t)
        t += interval
    if not timestamps or abs(timestamps[-1] - late) > interval * 0.25:
        timestamps.append(late)
    return timestamps


def coarse_timestamps(duration: float) -> list[float]:
    """
    Few samples for candidate screening (recall-oriented).

    Prefer mid-early / mid / mid-late over t=0 so common black intros do not
    dominate the only coarse hashes (low-info frames are dropped later anyway).
    """
    if duration <= 0:
        return [0.0]

    end_pad = min(0.5, max(0.05, duration * 0.02))
    late = max(0.0, duration - end_pad)

    # Fractions chosen to skip typical short black intros while staying cheap.
    if duration < 2.0:
        fracs = (0.35, 0.70)
    elif duration < 8.0:
        fracs = (0.25, 0.50, 0.75)
    else:
        # Cap absolute offsets so long videos stay cheap to hash
        points = [
            min(duration * 0.12, 45.0, late),
            min(duration * 0.35, 120.0, late),
            min(duration * 0.60, 240.0, late),
        ]
        seen: set[float] = set()
        out: list[float] = []
        for t in points:
            key = round(t, 3)
            if key not in seen:
                seen.add(key)
                out.append(min(max(t, 0.0), late))
        return out or [0.0]

    seen = set()
    out = []
    for frac in fracs:
        t = min(max(duration * frac, 0.0), late)
        key = round(t, 3)
        if key not in seen:
            seen.add(key)
            out.append(t)
    return out or [0.0]


def extract_frame(video: Path, timestamp: float, out_path: Path) -> bool:
    # Seek before -i for speed; fall back to input-seek if that yields nothing
    attempts = [
        ["-ss", f"{timestamp:.3f}", "-i", str(video)],
        ["-i", str(video), "-ss", f"{timestamp:.3f}"],
    ]
    for seek_args in attempts:
        cmd = [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            *seek_args,
            "-frames:v",
            "1",
            "-q:v",
            "2",
            "-y",
            str(out_path),
        ]
        result = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if result.returncode == 0 and out_path.is_file() and out_path.stat().st_size > 0:
            return True
        if out_path.exists():
            out_path.unlink(missing_ok=True)
    return False


def is_low_information_frame(img: Image.Image) -> bool:
    """True for near-black / near-white / flat frames that collide across unrelated clips."""
    gray = img.convert("L").resize((64, 64))
    # Pillow 14 deprecates getdata(); prefer get_flattened_data when present.
    flat = getattr(gray, "get_flattened_data", None)
    pixels = list(flat() if callable(flat) else gray.getdata())
    if not pixels:
        return True
    mean = sum(pixels) / len(pixels)
    var = sum((p - mean) ** 2 for p in pixels) / len(pixels)
    std = var**0.5
    if mean < NEAR_BLACK_MEAN:
        return True
    if mean > NEAR_WHITE_MEAN and std < LOW_VARIANCE_STD * 1.5:
        return True
    if std < LOW_VARIANCE_STD:
        return True
    return False


def compute_frame_hashes(video: Path, timestamps: Iterable[float], hash_size: int = 8) -> list[str]:
    """Compute pHash for informative sampled frames (hash_size=8 → 64-bit; good cross-res default)."""
    hashes: list[str] = []
    with tempfile.TemporaryDirectory(prefix="vdf-frames-") as tmp:
        tmpdir = Path(tmp)
        for i, ts in enumerate(timestamps):
            frame_path = tmpdir / f"frame_{i:04d}.jpg"
            if not extract_frame(video, ts, frame_path):
                continue
            try:
                with Image.open(frame_path) as img:
                    # Normalize geometry so resolution/aspect quirks matter less
                    img = img.convert("RGB")
                    img.thumbnail((512, 512))
                    if is_low_information_frame(img):
                        continue
                    h = imagehash.phash(img, hash_size=hash_size)
                    hashes.append(str(h))
            except OSError:
                continue
    return hashes


def hamming_distance(a: str, b: str) -> int:
    """Hex perceptual-hash distance (ImageHash hex strings)."""
    if len(a) != len(b):
        return max(len(a), len(b)) * 4
    return imagehash.hex_to_hash(a) - imagehash.hex_to_hash(b)


def durations_compatible(
    duration_a: float,
    duration_b: float,
    tolerance: float | None,
) -> bool:
    """False when both durations are known and relative difference exceeds tolerance."""
    if tolerance is None or tolerance < 0:
        return True
    if duration_a <= 0 or duration_b <= 0:
        return True
    longer = max(duration_a, duration_b)
    shorter = min(duration_a, duration_b)
    if longer <= 0:
        return True
    return (longer - shorter) / longer <= tolerance


def videos_are_similar(
    hashes_a: list[str],
    hashes_b: list[str],
    threshold: int,
    match_ratio: float = DEFAULT_MATCH_RATIO,
    *,
    min_matching_frames: int = MIN_MATCHING_FRAMES,
) -> bool:
    """True if enough informative frame pairs match (ratio + absolute multi-timestamp floor)."""
    if not hashes_a or not hashes_b:
        return False

    # Compare each frame in the shorter sequence to the closest frame in the longer one
    shorter, longer = (hashes_a, hashes_b) if len(hashes_a) <= len(hashes_b) else (hashes_b, hashes_a)
    matches = 0
    for ha in shorter:
        best = min(hamming_distance(ha, hb) for hb in longer)
        if best <= threshold:
            matches += 1
    needed = min(min_matching_frames, len(shorter))
    if matches < needed:
        return False
    return (matches / len(shorter)) >= match_ratio


def videos_are_coarse_candidates(
    hashes_a: list[str],
    hashes_b: list[str],
    threshold: int,
) -> bool:
    """Recall-oriented stage-1 screen: any single close informative frame → dense confirm."""
    if not hashes_a or not hashes_b:
        return False
    shorter, longer = (hashes_a, hashes_b) if len(hashes_a) <= len(hashes_b) else (hashes_b, hashes_a)
    for ha in shorter:
        if min(hamming_distance(ha, hb) for hb in longer) <= threshold:
            return True
    return False


def build_duplicate_groups(
    videos: list[VideoInfo],
    threshold: int,
    match_ratio: float,
    *,
    pair_filter: set[tuple[int, int]] | None = None,
    hash_attr: str = "frame_hashes",
    duration_tolerance: float | None = DEFAULT_DURATION_TOLERANCE,
) -> list[list[VideoInfo]]:
    """
    Group only on dense-confirmed pairwise edges.

    Coarse candidate edges never union alone — pair_filter must already be dense-validated
    (or None for --no-coarse full pairwise dense). Transitivity only follows confirmed edges.
    """
    n = len(videos)
    parent = list(range(n))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i: int, j: int) -> None:
        ri, rj = find(i), find(j)
        if ri != rj:
            parent[rj] = ri

    for i in range(n):
        for j in range(i + 1, n):
            if pair_filter is not None and (i, j) not in pair_filter:
                continue
            if not durations_compatible(
                videos[i].duration,
                videos[j].duration,
                duration_tolerance,
            ):
                continue
            ha = getattr(videos[i], hash_attr)
            hb = getattr(videos[j], hash_attr)
            if videos_are_similar(
                ha,
                hb,
                threshold=threshold,
                match_ratio=match_ratio,
            ):
                union(i, j)

    buckets: dict[int, list[VideoInfo]] = defaultdict(list)
    for i, v in enumerate(videos):
        buckets[find(i)].append(v)

    # Only groups with 2+ videos are duplicates
    groups = [g for g in buckets.values() if len(g) >= 2]
    groups.sort(key=lambda g: min(x.path for x in g))
    return groups


def find_coarse_candidate_pairs(
    videos: list[VideoInfo],
    threshold: int,
    *,
    duration_tolerance: float | None = DEFAULT_DURATION_TOLERANCE,
) -> set[tuple[int, int]]:
    """Recall-oriented candidates only; final groups still need dense confirmation."""
    pairs: set[tuple[int, int]] = set()
    n = len(videos)
    for i in range(n):
        for j in range(i + 1, n):
            if not durations_compatible(
                videos[i].duration,
                videos[j].duration,
                duration_tolerance,
            ):
                continue
            if videos_are_coarse_candidates(
                videos[i].coarse_hashes,
                videos[j].coarse_hashes,
                threshold=threshold,
            ):
                pairs.add((i, j))
    return pairs


def pick_best_to_keep(group: list[VideoInfo]) -> VideoInfo:
    """Highest resolution (width×height); tie-break by bitrate, then file size."""
    return max(group, key=lambda v: (v.pixels, v.bitrate, v.size_bytes))


def format_duration(seconds: float) -> str:
    if seconds <= 0:
        return "?"
    total = int(round(seconds))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"


def format_size(nbytes: int) -> str:
    units = ["B", "KB", "MB", "GB", "TB"]
    size = float(nbytes)
    for unit in units:
        if size < 1024 or unit == units[-1]:
            if unit == "B":
                return f"{int(size)} {unit}"
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{nbytes} B"


def format_bitrate(bps: int) -> str:
    if bps <= 0:
        return "?"
    return f"{bps / 1_000_000:.2f} Mbps"


def print_table_groups(groups: list[list[VideoInfo]]) -> None:
    if not groups:
        print("重複動画は見つかりませんでした。")
        return

    print(f"\n重複グループ: {len(groups)} 件\n")
    for idx, group in enumerate(groups, start=1):
        best = pick_best_to_keep(group)
        print(f"=== グループ {idx} ({len(group)} ファイル) ===")
        rows = []
        for v in sorted(group, key=lambda x: (-x.pixels, -x.bitrate, -x.size_bytes)):
            keep = v.path == best.path
            mark = "★ KEEP" if keep else "  delete候補"
            rows.append(
                [
                    mark,
                    v.resolution_label,
                    format_duration(v.duration),
                    format_size(v.size_bytes),
                    format_bitrate(v.bitrate),
                    v.path,
                ]
            )
        headers = ["判定", "解像度", "尺", "サイズ", "ビットレート", "パス"]
        if tabulate:
            print(tabulate(rows, headers=headers, tablefmt="simple"))
        else:
            print("\t".join(headers))
            for row in rows:
                print("\t".join(str(c) for c in row))
        print()


def groups_to_json(groups: list[list[VideoInfo]]) -> list[dict]:
    out = []
    for group in groups:
        best = pick_best_to_keep(group)
        items = []
        for v in sorted(group, key=lambda x: (-x.pixels, -x.bitrate, -x.size_bytes)):
            d = asdict(v)
            d.pop("frame_hashes", None)
            d.pop("coarse_hashes", None)
            d["keep"] = v.path == best.path
            d["recommendation"] = "keep" if v.path == best.path else "delete_candidate"
            items.append(d)
        out.append({"count": len(items), "files": items})
    return out


def map_parallel(
    items: list[T],
    fn: Callable[[T], R],
    *,
    jobs: int,
    on_progress: Callable[[int, int, T, R | BaseException], None] | None = None,
) -> list[R | BaseException]:
    """Run fn over items with a thread pool; preserve input order in results."""
    if not items:
        return []
    workers = max(1, min(jobs, len(items)))
    results: list[R | BaseException | None] = [None] * len(items)
    done = 0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        future_map = {pool.submit(fn, item): idx for idx, item in enumerate(items)}
        for fut in as_completed(future_map):
            idx = future_map[fut]
            try:
                value: R | BaseException = fut.result()
            except BaseException as exc:  # noqa: BLE001 — surface per-item failures
                value = exc
            results[idx] = value
            done += 1
            if on_progress is not None:
                on_progress(done, len(items), items[idx], value)
    return [r if r is not None else RuntimeError("missing result") for r in results]


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="フォルダ内の動画を視覚的類似度で重複検出し、残すべき高解像度ファイルを推奨します（削除はしません）。",
    )
    parser.add_argument(
        "folder",
        type=Path,
        help="調査するフォルダのパス",
    )
    parser.add_argument(
        "-r",
        "--recursive",
        action="store_true",
        help="サブフォルダも再帰的に検索する",
    )
    parser.add_argument(
        "--interval-minutes",
        type=float,
        default=10.0,
        help="フレーム抽出間隔（分）。短い動画は開始/中間/終盤を抽出 (default: 10)",
    )
    parser.add_argument(
        "--threshold",
        type=int,
        default=DEFAULT_THRESHOLD,
        help=(
            "知覚ハッシュの Hamming 距離しきい値（密確認）。小さいほど厳密 "
            f"(default: {DEFAULT_THRESHOLD}; previously 10)"
        ),
    )
    parser.add_argument(
        "--match-ratio",
        type=float,
        default=DEFAULT_MATCH_RATIO,
        help=(
            "密確認で重複とみなす一致フレーム割合 0–1 "
            f"(default: {DEFAULT_MATCH_RATIO}; previously 0.5)。"
            f"かつ一致フレーム数が最大 {MIN_MATCHING_FRAMES} 以上必要"
        ),
    )
    parser.add_argument(
        "--max-duration-diff",
        type=float,
        default=DEFAULT_DURATION_TOLERANCE,
        metavar="FRAC",
        help=(
            "尺の相対差がこの割合を超えるペアは候補・確定から除外 "
            f"(default: {DEFAULT_DURATION_TOLERANCE})。無効化は --no-duration-gate"
        ),
    )
    parser.add_argument(
        "--no-duration-gate",
        action="store_true",
        help="尺差ゲートを無効化し、尺が大きく違う動画も比較する",
    )
    parser.add_argument(
        "-j",
        "--jobs",
        type=int,
        default=None,
        metavar="N",
        help=f"並列ワーカー数（ffprobe / フレーム抽出 / ハッシュ）。省略時は CPU 数 ({default_jobs()})",
    )
    parser.add_argument(
        "--no-coarse",
        action="store_true",
        help="粗い先出しを無効化し、全動画を密なフレーム抽出で比較する",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        help="結果を JSON で出力する",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="解析せず、見つかった動画ファイル一覧だけ表示する",
    )
    parser.add_argument(
        "-q",
        "--quiet",
        action="store_true",
        help="進捗メッセージを抑制する",
    )
    return parser.parse_args(argv)


def emit_progress(message: str, *, json_mode: bool, quiet: bool, **extra: object) -> None:
    """Human progress on stdout (CLI) or structured lines on stderr (JSON/GUI)."""
    if quiet:
        return
    if json_mode:
        payload = {"type": "progress", "message": message, **extra}
        print(json.dumps(payload, ensure_ascii=False), file=sys.stderr, flush=True)
    else:
        print(message, flush=True)


def _probe_one(path: Path) -> VideoInfo:
    return probe_video(path)


def _hash_one(args: tuple[str, list[float]]) -> list[str]:
    path_str, stamps = args
    return compute_frame_hashes(Path(path_str), stamps)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    require_ffmpeg()

    jobs = default_jobs() if args.jobs is None else max(1, args.jobs)
    use_coarse = not args.no_coarse
    duration_tolerance: float | None = (
        None if args.no_duration_gate else max(0.0, float(args.max_duration_diff))
    )
    # Coarse stage stays recall-oriented; dense confirmation uses the strict threshold.
    coarse_threshold = args.threshold + COARSE_THRESHOLD_SLACK

    folder = args.folder.expanduser().resolve()
    try:
        videos_paths = list_videos(folder, recursive=args.recursive)
    except FileNotFoundError as exc:
        print(f"エラー: {exc}", file=sys.stderr)
        return 1

    if not videos_paths:
        msg = f"動画ファイルが見つかりませんでした: {folder}"
        if args.json_output:
            print(
                json.dumps(
                    {
                        "folder": str(folder),
                        "video_count": 0,
                        "duplicate_groups": [],
                        "note": msg,
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
        else:
            print(msg)
        return 0

    emit_progress(f"対象フォルダ: {folder}", json_mode=args.json_output, quiet=args.quiet)
    emit_progress(
        f"動画ファイル数: {len(videos_paths)}",
        json_mode=args.json_output,
        quiet=args.quiet,
        current=0,
        total=len(videos_paths),
        phase="listing",
    )
    if args.recursive:
        emit_progress("モード: 再帰検索", json_mode=args.json_output, quiet=args.quiet)
    duration_note = (
        "尺ゲートなし"
        if duration_tolerance is None
        else f"尺差≤{duration_tolerance:.0%}"
    )
    emit_progress(
        f"抽出間隔: {args.interval_minutes} 分 / 並列: {jobs} / "
        f"threshold={args.threshold} match-ratio={args.match_ratio} / {duration_note} / "
        f"{'粗い先出し→密確認' if use_coarse else '密抽出のみ'}",
        json_mode=args.json_output,
        quiet=args.quiet,
        jobs=jobs,
        coarse=use_coarse,
        threshold=args.threshold,
        match_ratio=args.match_ratio,
        duration_tolerance=duration_tolerance,
    )

    if args.dry_run:
        print("\n[dry-run] 検出された動画:")
        for p in videos_paths:
            print(f"  {p}")
        print("\n削除は行いません（本ツールは推奨表示のみです）。")
        return 0

    total = len(videos_paths)

    # --- Stage: parallel ffprobe ---
    emit_progress(
        f"メタデータ取得中（並列 {jobs}）…",
        json_mode=args.json_output,
        quiet=args.quiet,
        phase="probing",
        current=0,
        total=total,
        jobs=jobs,
    )

    def on_probe_progress(done: int, n: int, path: Path, result: object) -> None:
        name = path.name
        if isinstance(result, BaseException):
            msg = f"[{done}/{n}] 解析失敗: {name}"
        else:
            msg = f"[{done}/{n}] メタデータ: {name}"
        emit_progress(
            msg,
            json_mode=args.json_output,
            quiet=args.quiet,
            current=done,
            total=n,
            phase="probing",
            file=str(path),
        )

    probe_results = map_parallel(
        videos_paths,
        _probe_one,
        jobs=jobs,
        on_progress=on_probe_progress,
    )

    videos: list[VideoInfo] = []
    for path, result in zip(videos_paths, probe_results):
        if isinstance(result, BaseException):
            print(f"  警告: 解析失敗 ({path}): {result}", file=sys.stderr)
            continue
        videos.append(result)

    if len(videos) < 2:
        msg = "比較可能な動画が2本未満のため、重複判定をスキップします。"
        if args.json_output:
            print(
                json.dumps(
                    {
                        "folder": str(folder),
                        "video_count": len(videos),
                        "duplicate_groups": [],
                        "note": msg,
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
        else:
            print(msg)
        return 0

    candidate_pairs: set[tuple[int, int]] | None = None

    if use_coarse:
        # --- Stage 1: coarse early-frame hashes ---
        emit_progress(
            "粗い先出し: 早期フレームを抽出中…",
            json_mode=args.json_output,
            quiet=args.quiet,
            phase="coarse",
            current=0,
            total=len(videos),
            jobs=jobs,
        )

        coarse_jobs = [
            (v.path, coarse_timestamps(v.duration)) for v in videos
        ]

        def on_coarse_progress(done: int, n: int, item: tuple[str, list[float]], result: object) -> None:
            name = Path(item[0]).name
            if isinstance(result, BaseException):
                msg = f"[{done}/{n}] 粗い抽出失敗: {name}"
            else:
                n_hashes = len(result) if isinstance(result, list) else 0
                msg = f"[{done}/{n}] 粗い抽出: {name} (frames={n_hashes})"
            emit_progress(
                msg,
                json_mode=args.json_output,
                quiet=args.quiet,
                current=done,
                total=n,
                phase="coarse",
                file=item[0],
            )

        coarse_results = map_parallel(
            coarse_jobs,
            _hash_one,
            jobs=jobs,
            on_progress=on_coarse_progress,
        )

        kept: list[VideoInfo] = []
        for v, result in zip(videos, coarse_results):
            if isinstance(result, BaseException):
                print(f"  警告: 粗いフレーム抽出失敗 ({v.path}): {result}", file=sys.stderr)
                continue
            if not result:
                if not args.quiet:
                    print(f"  警告: フレーム抽出に失敗しました — スキップ: {v.path}", file=sys.stderr)
                continue
            v.coarse_hashes = result
            kept.append(v)
        videos = kept

        if len(videos) < 2:
            msg = "比較可能な動画が2本未満のため、重複判定をスキップします。"
            if args.json_output:
                print(
                    json.dumps(
                        {
                            "folder": str(folder),
                            "video_count": len(videos),
                            "duplicate_groups": [],
                            "note": msg,
                        },
                        ensure_ascii=False,
                        indent=2,
                    )
                )
            else:
                print(msg)
            return 0

        emit_progress(
            "粗い先出し: 候補ペアを抽出中…",
            json_mode=args.json_output,
            quiet=args.quiet,
            phase="coarse_compare",
            current=len(videos),
            total=len(videos),
        )
        candidate_pairs = find_coarse_candidate_pairs(
            videos,
            threshold=coarse_threshold,
            duration_tolerance=duration_tolerance,
        )
        candidate_indices = sorted({i for pair in candidate_pairs for i in pair})
        emit_progress(
            f"粗い先出し: 候補ペア {len(candidate_pairs)} / 対象動画 {len(candidate_indices)}",
            json_mode=args.json_output,
            quiet=args.quiet,
            phase="coarse_compare",
            current=len(videos),
            total=len(videos),
            candidate_pairs=len(candidate_pairs),
            candidate_videos=len(candidate_indices),
        )

        if not candidate_pairs:
            if args.json_output:
                payload = {
                    "folder": str(folder),
                    "video_count": len(videos),
                    "duplicate_groups": [],
                    "note": "このツールはファイルを削除しません。recommendation を参考にしてください。",
                }
                print(json.dumps(payload, ensure_ascii=False, indent=2))
            else:
                print_table_groups([])
                print("※ このツールはファイルを削除しません。★ KEEP 以外は削除候補の目安です。")
            return 0

        # --- Stage 2: dense hashes only for candidates ---
        emit_progress(
            f"密確認: 候補 {len(candidate_indices)} 本を詳細サンプリング中…",
            json_mode=args.json_output,
            quiet=args.quiet,
            phase="dense",
            current=0,
            total=len(candidate_indices),
            jobs=jobs,
        )

        dense_items = [
            (idx, videos[idx].path, sample_timestamps(videos[idx].duration, args.interval_minutes))
            for idx in candidate_indices
        ]
        dense_jobs = [(path, stamps) for _, path, stamps in dense_items]

        def on_dense_progress(done: int, n: int, item: tuple[str, list[float]], result: object) -> None:
            name = Path(item[0]).name
            if isinstance(result, BaseException):
                msg = f"[{done}/{n}] 密抽出失敗: {name}"
            else:
                n_hashes = len(result) if isinstance(result, list) else 0
                msg = f"[{done}/{n}] 密抽出: {name} (frames={n_hashes})"
            emit_progress(
                msg,
                json_mode=args.json_output,
                quiet=args.quiet,
                current=done,
                total=n,
                phase="dense",
                file=item[0],
            )

        dense_results = map_parallel(
            dense_jobs,
            _hash_one,
            jobs=jobs,
            on_progress=on_dense_progress,
        )

        for (idx, _path, _stamps), result in zip(dense_items, dense_results):
            if isinstance(result, BaseException):
                print(f"  警告: 密フレーム抽出失敗 ({videos[idx].path}): {result}", file=sys.stderr)
                videos[idx].frame_hashes = []
                continue
            videos[idx].frame_hashes = result
            if not result and not args.quiet:
                print(
                    f"  警告: フレーム抽出に失敗しました — 密確認スキップ: {videos[idx].path}",
                    file=sys.stderr,
                )

        # Drop pairs whose dense hashes are missing
        valid_pairs = {
            (i, j)
            for i, j in candidate_pairs
            if videos[i].frame_hashes and videos[j].frame_hashes
        }
        candidate_pairs = valid_pairs
    else:
        # Dense-only path (legacy / --no-coarse)
        emit_progress(
            f"フレーム抽出中（並列 {jobs}）…",
            json_mode=args.json_output,
            quiet=args.quiet,
            phase="analyzing",
            current=0,
            total=len(videos),
            jobs=jobs,
        )
        dense_jobs = [
            (v.path, sample_timestamps(v.duration, args.interval_minutes)) for v in videos
        ]

        def on_analyze_progress(done: int, n: int, item: tuple[str, list[float]], result: object) -> None:
            name = Path(item[0]).name
            if isinstance(result, BaseException):
                msg = f"[{done}/{n}] 解析失敗: {name}"
            else:
                n_hashes = len(result) if isinstance(result, list) else 0
                info = next((x for x in videos if x.path == item[0]), None)
                detail = ""
                if info is not None:
                    detail = f" ({info.resolution_label}, {format_duration(info.duration)}, frames={n_hashes})"
                msg = f"[{done}/{n}] 解析中: {name}{detail}"
            emit_progress(
                msg,
                json_mode=args.json_output,
                quiet=args.quiet,
                current=done,
                total=n,
                phase="analyzing",
                file=item[0],
            )

        dense_results = map_parallel(
            dense_jobs,
            _hash_one,
            jobs=jobs,
            on_progress=on_analyze_progress,
        )
        kept = []
        for v, result in zip(videos, dense_results):
            if isinstance(result, BaseException):
                print(f"  警告: 解析失敗 ({v.path}): {result}", file=sys.stderr)
                continue
            if not result:
                if not args.quiet:
                    print(f"  警告: フレーム抽出に失敗しました — スキップ: {v.path}", file=sys.stderr)
                continue
            v.frame_hashes = result
            kept.append(v)
        videos = kept
        if len(videos) < 2:
            msg = "比較可能な動画が2本未満のため、重複判定をスキップします。"
            if args.json_output:
                print(
                    json.dumps(
                        {
                            "folder": str(folder),
                            "video_count": len(videos),
                            "duplicate_groups": [],
                            "note": msg,
                        },
                        ensure_ascii=False,
                        indent=2,
                    )
                )
            else:
                print(msg)
            return 0

    emit_progress(
        "類似度を比較しています…",
        json_mode=args.json_output,
        quiet=args.quiet,
        phase="comparing",
        current=len(videos),
        total=len(videos),
    )

    groups = build_duplicate_groups(
        videos,
        threshold=args.threshold,
        match_ratio=args.match_ratio,
        pair_filter=candidate_pairs,
        hash_attr="frame_hashes",
        duration_tolerance=duration_tolerance,
    )

    if args.json_output:
        payload = {
            "folder": str(folder),
            "video_count": len(videos),
            "duplicate_groups": groups_to_json(groups),
            "note": "このツールはファイルを削除しません。recommendation を参考にしてください。",
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print_table_groups(groups)
        print("※ このツールはファイルを削除しません。★ KEEP 以外は削除候補の目安です。")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
