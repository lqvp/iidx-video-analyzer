---
name: iidx-video-overlay-analysis
description: beatmania IIDXのプレイ動画をHUD・手元・入力の3系統で並列解析し、検証済みデータと分析パネル付きオーバーレイ動画を作る。弐寺動画、プレイ動画解析、手元解析、スコア推移、入力密度、オーバーレイ動画で使う。
---

# beatmania IIDX プレイ動画解析・オーバーレイ生成

ユーザーのIIDXプレイ動画から、スコア/判定/ゲージ推移、手の動き、入力イベント・密度を抽出し、元動画の右側に解析パネル付きのオーバーレイ動画を作る。単に目視で感想を言うのではなく、3系統を独立に抽出して突合し、数値の根拠を残すことが重要。

## 適用条件と限界

- 現在のrendererは **1920x1080 / 60fps / 1P側SP / 下部中央に手元カメラ** のキャプチャ向け。これを満たさない場合は、解析座標とrendererのレーン/手元座標をその動画に合わせて調整する。調整しないまま無理に実行しない。
- 出力は元映像1920x1080の右に640pxパネルを足した **2560x1080 / 60fps / 音声付きmp4**。
- 入力解析は光学抽出であり、実打鍵ログではない。レーンビームとコントローラUIを突合した推定として扱う。
- 手元解析はMediaPipeの検出に依存する。検出できない区間を想像で埋めない。
- HUD数字はOCR/テンプレート抽出なので、最終リザルトとの突合を必須とする。

## 最短手順

1. 動画を保存し、`ffprobe` で解像度・fps・長さを確認する。1920x1080/60fpsでなければユーザーに確認するか、座標・時間軸を改造したうえでその旨を明記する。
2. 3つの子セッションを **同時に** 立てる。直列に待たない。
   - HUDスコア抽出: `prompts/hud_extraction.md`
   - 手元モーション抽出: `prompts/hand_extraction.md`
   - 入力イベント抽出: `prompts/input_extraction.md`
3. 子セッションには動画attachment URLを渡し、プロンプト中の `{VIDEO_URL}` / `{VIDEO_PATH}` を埋める。子セッションは親のファイルシステムを共有しないので、プロンプト本文に加えて `DATA_CONTRACT.md` の該当schemaも添付または貼り付ける。ローカルパスだけを参照させない。
4. 子セッション待ちの間に親側で作業ディレクトリ、依存関係、renderer、レポート雛形を準備する。親が何もせず待つのは禁止。
5. 子セッション成果物を集め、下記「統合検証」を必ず行う。矛盾があるまま描画しない。
6. まず代表時刻の `--framepng` を作って目視確認し、問題なければ `render_parallel.py` で本描画する。
7. オーバーレイ動画、分析レポート、生データarchiveをユーザーへ返す。

## ファイルの場所

このSKILL.mdと同じディレクトリに renderer がある。見つからない場合は次で探す。

```bash
SKILL_DIR=$(find /opt/.devin/plugins_cache/cache -path '*/skills/iidx-video-overlay-analysis' -type d -printf '%T@ %p\n' 2>/dev/null | sort -nr | head -n1 | cut -d' ' -f2-)
ls "$SKILL_DIR"
```

必要ファイル:

- `render_overlay.py` — 単一区間描画、プレビューPNG生成
- `render_parallel.py` — 区間並列描画、concat、元音声合成、decode検証
- `DATA_CONTRACT.md` — 子セッション成果物の必須schema
- `prompts/hud_extraction.md`
- `prompts/hand_extraction.md`
- `prompts/input_extraction.md`
- `requirements.txt`

## 環境準備

ffmpegとPython3が必要。Python依存は renderer/extraction で共通に使える。

```bash
python3 -m pip install -r "$SKILL_DIR/requirements.txt"
```

MediaPipeで `module 'mediapipe' has no attribute 'solutions'` が出たら、1.x系を使っている可能性が高い。再現済みの組合せは `mediapipe==0.10.15`, `numpy==1.26.4`, `opencv-python-headless==4.10.0.84`。OpenCV 5系やnumpy 2系に引きずられた時はこの組合せへ戻す。

日本語パネルには Noto Sans CJK を使う。無ければDejaVuへfallbackするが、日本語が欠ける環境では `fonts-noto-cjk` を入れる。

## 子セッションへの分配

子セッションは独立させ、役割を混ぜない。各プロンプトをほぼそのまま渡し、動画URLとローカルパスだけ埋める。親は各子セッションの最終報告だけでなく、**必須ファイルそのもの**を回収する。

### HUD担当

成果物: `hud_telemetry_10fps.json`

重要点:
- 最終リザルト画面をground truthにする
- `EX = PG*2 + GR`、総ノーツ、最終スコアを突合する
- `timeline` は10fps、`summary_1s`/`summary_5s` を作る
- リザルト静止画面をgameplayとして扱わない

### 手元担当

成果物: `hand_summary.json`, `hand_overlay_data.json`

重要点:
- hand camera cropを動画ごとに再確認する
- rendererが使うのはfull-frame座標
- 検出失敗はnull/検出率として残す
- 左右手移動量、打鍵様イベント、皿到達、鍵分担を入れる

### 入力担当

成果物: `lane_activity_30fps.csv`, `input_events.csv`, `density_1s.csv`, `summary.json`

重要点:
- レーンビームとコントローラUIを独立に見て突合する
- onsetをイベント化し、同時押しをchordとして残す
- 15NPS/2秒burst sectionsを必ず作る
- 非プレイ区間を入力に混ぜない

## 統合検証

描画前に最低限これを確認する。pass/failだけでなく、ずれがあるなら原因を潰す。

1. `hud.metadata.total_notes * 2 == hud.metadata.max_ex_score`
2. 最終 `score == pg*2 + gr`
3. `judged_notes` が総ノーツを超えない
4. HUDの `first_judged_note_sec` / `last_judged_note_sec` と入力イベントの最初/最後が大きくずれない。数秒以内でなければ時刻軸を疑う
5. `input_events.csv` のイベント数が総ノーツに対して極端に少ない/多い場合は、onset閾値か連続点灯分解を疑う
6. `hand_overlay_data.json` の `trajectory_15fps` がfull-frame座標を含む
7. 手元/入力の左右負荷が矛盾する場合、どちらかが逆ではないか確認する。矛盾を隠して平均化しない
8. result screen以降に入力ストリップや手元軌跡を表示しない。rendererは `hud.milestones.hud_active_end_sec` または最終gameplay行を使う

## プレビュー描画

必ず短いプレビューで確認してから全量描画する。代表時刻は序盤・発狂・終盤/リザルトの3枚が望ましい。

```bash
python3 "$SKILL_DIR/render_overlay.py" \
  --video /path/to/video.mp4 \
  --hud-json /path/to/hud_telemetry_10fps.json \
  --hand-overlay /path/to/hand_overlay_data.json \
  --hand-summary /path/to/hand_summary.json \
  --lane-csv /path/to/lane_activity_30fps.csv \
  --events-csv /path/to/input_events.csv \
  --density-csv /path/to/density_1s.csv \
  --input-summary /path/to/summary.json \
  --framepng /path/to/preview_60s.png --time 60
```

確認点:
- 曲名/難易度が正しい
- 右パネルのスコア、判定、ゲージが元映像と整合する
- 入力ストリップがプレイ中だけに出る
- 手元軌跡が手元カメラ上に乗る
- リザルト画面で不要な入力/手元オーバーレイが残らない
- 日本語フォントが欠けていない

## 本描画

`render_parallel.py` はフレーム範囲をworker数で分割し、各partをx264で描画してconcatし、元音声を付ける。decode検証まで行う。

```bash
python3 "$SKILL_DIR/render_parallel.py" \
  --video /path/to/video.mp4 \
  --hud-json /path/to/hud_telemetry_10fps.json \
  --hand-overlay /path/to/hand_overlay_data.json \
  --hand-summary /path/to/hand_summary.json \
  --lane-csv /path/to/lane_activity_30fps.csv \
  --events-csv /path/to/input_events.csv \
  --density-csv /path/to/density_1s.csv \
  --input-summary /path/to/summary.json \
  --out /path/to/output_analysis_overlay.mp4 \
  --workers 4
```

時間が厳しい時だけ `--workers` を増やす。ffmpeg/x264とPython描画の両方がCPUを使うので、worker数を無闇に増やさない。失敗したpartはworkdirの `part_XX.log` を見る。`--keep-parts` を付けるとpartとconcatリストを残せる。

短区間だけ試す時:

```bash
python3 "$SKILL_DIR/render_parallel.py" ... --start-frame 3600 --end-frame 3720 --workers 2
```

## 分析レポートに入れるもの

ユーザーが「事細かに解析して」と言った時は、動画だけでなく日本語レポートを付ける。少なくとも次を入れる。

1. 曲名、難易度、総ノーツ、最終EX、EXレート、DJ LEVEL、次ランクまでの差
2. クリアタイプ、自己ベスト差、ライバル差、ミスカウント/BP
3. 精度推移、FAST/SLOW傾向、ゲージ推移、危険区間と回復区間
4. 最大NPS、発狂区間、同時押し、皿集中、左右負荷
5. 手元の移動距離、速度、打鍵様動作、皿到達率、鍵分担
6. スコアを落とした具体的秒区間と、改善時に見るべき区間
7. 解析限界: OCR誤読、光学的入力推定、MediaPipe検出欠損など

数値は勝手に丸めすぎない。EX差は整数、NPSは小数1〜2桁、割合は小数1〜2桁で書く。断定できない運指や意図は「推定」「傾向」と書く。

## 成果物の渡し方

最終返信は簡潔でよいが、少なくとも次を添付/提示する。

- 解析オーバーレイ動画 mp4
- 詳細レポート md
- 解析データ一式 zip（JSON/CSV/必要なら可視化PNG）
- 代表プレビュー画像（ユーザーがすぐ内容を把握できる場合）

動画が大きい場合でも、ユーザーが求めた成果物ならattachmentとして返す。repository backup用に大容量動画を無断でコミットしない。元動画・完成動画はユーザーの著作/プレイ記録なので、repoにはソース・skill・小さな例・レポート程度に留めるのが無難。

## 既知の落とし穴

- `mediapipe` 1.x系は `mp.solutions` が無い。0.10.15を使う。
- numpy 2系とOpenCV 5系の組合せでMediaPipe依存が壊れやすい。
- `nohup` や並列ログを出す前に出力ディレクトリを作る。
- リザルト画面でも下部UIが光って見えることがある。`in_gameplay` を見ずに入力検出すると偽入力になる。
- 手元cropは動画/配信レイアウトでずれる。過去動画の座標を無検証で使い回さない。
- OCRだけで見るとスコア桁落ち/判定誤読が起きる。単調性と最終リザルトで補正する。
