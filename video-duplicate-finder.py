#!/usr/bin/env python3
"""
Video Duplicate Finder
----------------------
Find visually duplicate videos in a folder using perceptual hashes of
sampled frames (works across different resolutions/codecs). Never deletes
files — only reports groups and marks the recommended keep file.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Iterable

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


@dataclass
class VideoInfo:
    path: str
    duration: float  # seconds
    width: int
    height: int
    bitrate: int  # bits per second (0 if unknown)
    size_bytes: int
    frame_hashes: list[str] = field(default_factory=list)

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


def compute_frame_hashes(video: Path, timestamps: Iterable[float], hash_size: int = 8) -> list[str]:
    """Compute pHash for each sampled frame (hash_size=8 → 64-bit; good cross-res default)."""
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


def videos_are_similar(
    hashes_a: list[str],
    hashes_b: list[str],
    threshold: int,
    match_ratio: float = 0.5,
) -> bool:
    """True if enough frame pairs match within Hamming threshold (majority / average)."""
    if not hashes_a or not hashes_b:
        return False

    # Compare each frame in the shorter sequence to the closest frame in the longer one
    shorter, longer = (hashes_a, hashes_b) if len(hashes_a) <= len(hashes_b) else (hashes_b, hashes_a)
    matches = 0
    for ha in shorter:
        best = min(hamming_distance(ha, hb) for hb in longer)
        if best <= threshold:
            matches += 1
    return (matches / len(shorter)) >= match_ratio


def build_duplicate_groups(
    videos: list[VideoInfo],
    threshold: int,
    match_ratio: float,
) -> list[list[VideoInfo]]:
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
            if videos_are_similar(
                videos[i].frame_hashes,
                videos[j].frame_hashes,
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
            d["keep"] = v.path == best.path
            d["recommendation"] = "keep" if v.path == best.path else "delete_candidate"
            items.append(d)
        out.append({"count": len(items), "files": items})
    return out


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
        default=10,
        help="知覚ハッシュの Hamming 距離しきい値。小さいほど厳密 (default: 10)",
    )
    parser.add_argument(
        "--match-ratio",
        type=float,
        default=0.5,
        help="重複判定に必要な一致フレーム割合 0–1 (default: 0.5)",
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


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    require_ffmpeg()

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
    emit_progress(
        f"抽出間隔: {args.interval_minutes} 分",
        json_mode=args.json_output,
        quiet=args.quiet,
    )

    if args.dry_run:
        print("\n[dry-run] 検出された動画:")
        for p in videos_paths:
            print(f"  {p}")
        print("\n削除は行いません（本ツールは推奨表示のみです）。")
        return 0

    videos: list[VideoInfo] = []
    total = len(videos_paths)
    for i, path in enumerate(videos_paths, start=1):
        emit_progress(
            f"[{i}/{total}] 解析中: {path.name}",
            json_mode=args.json_output,
            quiet=args.quiet,
            current=i,
            total=total,
            phase="analyzing",
            file=str(path),
        )
        try:
            info = probe_video(path)
            stamps = sample_timestamps(info.duration, args.interval_minutes)
            info.frame_hashes = compute_frame_hashes(path, stamps)
            if not info.frame_hashes:
                if not args.quiet:
                    print(f"  警告: フレーム抽出に失敗しました — スキップ: {path}", file=sys.stderr)
                continue
            videos.append(info)
            detail = (
                f"  {info.resolution_label}, {format_duration(info.duration)}, "
                f"frames={len(info.frame_hashes)}"
            )
            emit_progress(detail, json_mode=args.json_output, quiet=args.quiet)
        except Exception as exc:  # noqa: BLE001 — continue scanning other files
            print(f"  警告: 解析失敗 ({path}): {exc}", file=sys.stderr)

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
        current=total,
        total=total,
    )

    groups = build_duplicate_groups(
        videos,
        threshold=args.threshold,
        match_ratio=args.match_ratio,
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
