# 動画重複ファインダー（Electron GUI）

フォルダ内の動画を**見た目の類似度**で比較し、解像度・コーデックが違っても同じ内容の重複を検出するデスクトップアプリです。各グループで残すべき高解像度ファイルに **★ KEEP** を付けて表示します。

- **既定はレポートのみ**（自動削除しません）
- 削除は GUI 上で候補を選び、確認ダイアログ後のみ実行できます
- 検出ロジックは既存の `video-duplicate-finder.py` を子プロセスとして呼び出します

## 必要なもの

1. **Node.js 18+**（`npm` 同梱）
2. **Python 3.9+**
3. **ffmpeg / ffprobe**（動画情報の取得とフレーム抽出）
   - Arch Linux: `sudo pacman -S ffmpeg`
   - macOS: `brew install ffmpeg`
   - Ubuntu/Debian: `sudo apt install ffmpeg`
   - Windows: [ffmpeg.org](https://ffmpeg.org/download.html) から導入し PATH を通す

## セットアップ

プロジェクトフォルダ（この README と同じ場所）で:

```bash
# 1) Python 依存（推奨: 仮想環境）
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 2) Electron / Node 依存
npm install
```

アプリ起動時は、同フォルダの `.venv` があればその Python を優先して使います。

## 起動

```bash
npm start
```

`package.json` の `pack` はパッケージ化のプレースホルダです（現状はメッセージのみ）。

## 使い方（GUI）

1. **参照…** で調査するフォルダを選ぶ
2. 必要ならオプションを調整する
   - サブフォルダも再帰検索
   - 抽出間隔（分）… フレームを取る間隔。短い動画は開始 / 中間 / 終盤を抽出
   - 類似しきい値（Hamming）… 小さいほど厳密（既定 `6`、以前は `10`）
   - 一致割合（0–1）… 重複とみなすフレーム一致率（既定 `0.7`、以前は `0.5`）。密確認では一致フレームも原則 2 以上必要
   - 並列数（jobs）… 空欄なら CPU 数。ffprobe / フレーム抽出を並列実行
   - 粗い先出しを無効… オフ（既定）では早期フレームで候補を絞り、候補だけ密サンプリングして厳密に確定
3. **スキャン開始** を押す（進捗は `メタデータ → 粗い先出し → 密確認 → 比較` と表示されます）
4. 結果の重複グループを確認
   - **★ KEEP** … 残す推奨（解像度 → ビットレート → サイズ順）
   - **delete候補** … 内容は似ているが KEEP より劣るファイル
5. 削除する場合のみ、候補にチェック → **選択を削除…** → 確認ダイアログで実行

パスをクリックすると、OS のファイルマネージャでそのファイルの場所を開けます。

## CLI も利用可能

GUI と同じ Python スクリプトを直接実行できます。

```bash
source .venv/bin/activate
python video-duplicate-finder.py /path/to/folder -r --json

# 並列数を指定（省略時は CPU 数）
python video-duplicate-finder.py /path/to/folder -j 8

# 粗い先出しを切って従来どおり全動画を密抽出
python video-duplicate-finder.py /path/to/folder --no-coarse

# 尺が大きく違うクリップも比較したい場合
python video-duplicate-finder.py /path/to/folder --no-duration-gate
```

### 高速化のしくみ（既定）

1. **並列**（`-j` / `--jobs`）… ffprobe・フレーム抽出・ハッシュをワーカープールで並列実行
2. **粗い先出し**… まず中盤寄りの数フレームだけで候補ペアを作り（しきい値は密確認より緩い＝`threshold + 4`）、候補だけ密サンプリングして厳密な `threshold` / `match-ratio` で確定。ほぼ真っ黒／平坦フレームは照合から除外。粗いエッジだけではグループ化しない。候補外は密抽出をスキップ

### 誤検知を抑える既定（旧 → 新）

| 項目 | 以前 | 現在 |
|------|------|------|
| `--threshold`（密確認） | `10` | `6` |
| `--match-ratio` | `0.5` | `0.7` |
| 低情報フレーム | そのまま照合 | ほぼ真っ黒 / 平坦は除外 |
| 一致フレーム数 | 割合のみ | サンプルが足りるときは ≥2 タイムスタンプ一致 |
| 尺差ゲート | なし | 相対差 >20% のペアは除外（`--no-duration-gate` で無効） |
| グループ化 | 密確認エッジで union-find | 変更なし（粗いエッジ単独では結合しない） |

削除は従来どおり確認パス経由のみ（Python 本体は削除しません）。

## プロジェクト構成

| パス | 内容 |
|------|------|
| `electron/main.js` | Electron メインプロセス（フォルダ選択・Python 起動・削除） |
| `electron/preload.js` | レンダラ向け安全な API 橋渡し |
| `renderer/` | GUI（HTML / CSS / JS） |
| `video-duplicate-finder.py` | 検出本体（`--json` 時は進捗を stderr、結果 JSON を stdout） |
| `requirements.txt` | Python 依存 |
| `package.json` | Node / Electron 依存とスクリプト |

## トラブルシューティング

- **Python の起動に失敗** → `.venv` を作成し `pip install -r requirements.txt` を実行
- **ffmpeg が見つかりません** → `ffmpeg -version` / `ffprobe -version` が通るか確認
- **誤検知が多い** → しきい値をさらに下げる（例: `4`）、一致割合を上げる（例: `0.85`）
- **取りこぼしが多い** → しきい値を上げる（例: `8`〜`10`）、一致割合を下げる、抽出間隔を短くする。尺差で落ちる場合は `--no-duration-gate`。粗い先出しで取りこぼす場合は `--no-coarse`
- **CPU を抑えたい / フル活用したい** → `--jobs 2` や `--jobs 16` で調整

## 安全について

本ツールの Python 側はファイルを削除しません。GUI の削除機能も、ユーザーが候補を選び確認ダイアログで明示的に同意した場合にのみ実行されます。
