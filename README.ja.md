# 動画重複ファインダー（Video Duplicate Finder）

フォルダ内の動画を**見た目の類似度**で比較し、解像度・コーデックが違っても同じ内容の重複を検出するデスクトップアプリです。各グループで残すべき高解像度ファイルに **★ KEEP** を付けて表示します。

- **既定はレポートのみ**（自動削除しません）
- 削除は GUI 上で候補を選び、確認ダイアログ後のみ実行できます
- 検出ロジックは `video-duplicate-finder.py` を子プロセスとして呼び出します

**English:** [README.md](./README.md)

## ダウンロード（リリース）

[GitHub Releases](https://github.com/a25136sh/video-duplicate-finder/releases) に OS 別のインストーラ／アーカイブを公開します。

| OS | 主な形式 |
|----|----------|
| Linux | `.AppImage`, `.deb` |
| Windows | NSIS インストーラ（`.exe`）、portable `.exe` |
| macOS | `.dmg`, `.zip` |

Electron UI はパッケージされますが、**Python 3.9+ と ffmpeg/ffprobe はシステムに別途必要**です（同梱しません）。下の「必要なもの」を参照してください。

## 必要なもの

| 依存 | 必須? | 説明 |
|------|-------|------|
| **Node.js 18+** | ソース実行・ビルド時 | リリースバイナリだけ使う場合は不要 |
| **Python 3.9+** | **必須**（実行時） | `video-duplicate-finder.py` を起動 |
| **Pillow / ImageHash / tabulate** | **必須** | `pip install -r requirements.txt` |
| **ffmpeg / ffprobe** | **必須**（PATH） | フレーム抽出とメタデータ取得 |

正直なパッケージ方針: リリース成果物には Electron UI と Python スクリプトを含めますが、**Python 本体と ffmpeg は埋め込みません**。ご自身の環境へインストールしてください。

### システムツールの例

- Arch Linux: `sudo pacman -S ffmpeg python`
- Ubuntu/Debian: `sudo apt install ffmpeg python3 python3-venv python3-pip`
- macOS: `brew install ffmpeg python`
- Windows: [Python](https://www.python.org/downloads/) と [ffmpeg](https://ffmpeg.org/download.html) を入れ、PATH を通す

## ソースからのセットアップ

```bash
git clone https://github.com/a25136sh/video-duplicate-finder.git
cd video-duplicate-finder

python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt

npm install
```

同フォルダに `.venv` があれば、その Python を優先して使います。

## 起動

```bash
npm start
```

## ローカルでパッケージ化

```bash
npm run dist
npm run dist:linux
npm run dist:win
npm run dist:mac
```

成果物は `dist/` に出力されます。タグ `v*` を push すると GitHub Actions が Linux / Windows / macOS をビルドして Release に添付します。

## 使い方（GUI）

1. **参照…** で調査フォルダを選ぶ
2. 必要ならオプションを調整（再帰、抽出間隔、しきい値、一致割合、並列数、粗い先出し）
3. **スキャン開始**（進捗: メタデータ → 粗い先出し → 密確認 → 比較）
4. 結果の **★ KEEP** / 削除候補を確認
5. 削除する場合のみ、候補を選び **選択を削除…** → 確認ダイアログ

パスをクリックすると OS のファイルマネージャで場所を開けます。

### 言語（英語 / 日本語）

UI は **英語** と **日本語** に対応しています。

- 初回は OS のロケールに追随（`ja*` → 日本語、それ以外 → 英語）
- ヘッダの **Language / 言語** トグルでいつでも切替（`localStorage` に保存）

## CLI

```bash
source .venv/bin/activate
python video-duplicate-finder.py /path/to/folder -r --json
python video-duplicate-finder.py /path/to/folder -j 8
python video-duplicate-finder.py /path/to/folder --no-coarse
python video-duplicate-finder.py /path/to/folder --no-duration-gate
```

### 誤検知を抑える既定

| 項目 | 以前 | 現在 |
|------|------|------|
| `--threshold`（密確認） | `10` | `6` |
| `--match-ratio` | `0.5` | `0.7` |
| 低情報フレーム | 照合 | ほぼ真っ黒 / 平坦は除外 |
| 一致フレーム数 | 割合のみ | サンプルが足りるときは ≥2 |
| 尺差ゲート | なし | 相対差 >20% は除外（`--no-duration-gate` で無効） |

Python 本体は削除しません。GUI の削除も確認後のみです。

## トラブルシューティング

- **Python の起動に失敗** → `.venv` 作成と `pip install -r requirements.txt`
- **ffmpeg が見つからない** → `ffmpeg -version` / `ffprobe -version`
- **誤検知が多い** → しきい値を下げる、一致割合を上げる
- **取りこぼしが多い** → しきい値を上げる、一致割合を下げる、抽出間隔を短くする、`--no-duration-gate` / `--no-coarse`

## ライセンス

MIT
