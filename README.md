# iidx-video-analyzer

beatmania IIDXプレイ動画のHUD/入力/手元解析とオーバーレイ動画生成パイプライン。

このrepositoryは Devin skill `iidx-video-overlay-analysis` のbackup兼配布用です。3つの解析系統を子セッションへ並列化し、親セッションで統合検証・レンダリング・レポート作成を行います。

## できること

- HUDからスコア、判定、FAST/SLOW、グルーブゲージ、ライバル/自己ベスト差を10fpsで抽出
- MediaPipeによる左右手の軌跡、速度、移動量、打鍵様動作、皿到達率、鍵分担の推定
- レーンビームとコントローラUIを突合した入力イベント、NPS、同時押し、発狂区間の抽出
- 元映像1920x1080の右に640px解析パネルを追加した2560x1080/60fps/mp4を生成
- 抽出データの整合性検証と日本語レポート作成

## 対象動画

現行rendererは次を前提にしています。

- 1920x1080
- 60fps
- 1P側SP
- 下部中央に手元カメラがあるレイアウト

別レイアウトでは、HUD/手元/レーン座標を動画に合わせて調整してください。無調整で実行すると誤解析になります。

## 構成

```text
.devin-plugin/plugin.json
skills/iidx-video-overlay-analysis/
  SKILL.md
  DATA_CONTRACT.md
  render_overlay.py
  render_parallel.py
  requirements.txt
  prompts/
    hud_extraction.md
    hand_extraction.md
    input_extraction.md
examples/20261210-nothing-but-theory/
  iidx_play_analysis_report.md
  example_analysis_data.zip
  overlay_preview_60s.png
```

## 利用方法

Devinでは `skills/iidx-video-overlay-analysis/SKILL.md` をskillとして読み込み、動画を渡してください。手順・子セッションへの分配・統合検証・レポート要件はSKILL.md側にまとまっています。

レンダリングだけ手動で試す場合は、必要な解析データを用意して次を実行します。

```bash
python3 -m pip install -r skills/iidx-video-overlay-analysis/requirements.txt

python3 skills/iidx-video-overlay-analysis/render_parallel.py \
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

短区間プレビュー:

```bash
python3 skills/iidx-video-overlay-analysis/render_overlay.py \
  --video /path/to/video.mp4 \
  --hud-json /path/to/hud_telemetry_10fps.json \
  --hand-overlay /path/to/hand_overlay_data.json \
  --hand-summary /path/to/hand_summary.json \
  --lane-csv /path/to/lane_activity_30fps.csv \
  --events-csv /path/to/input_events.csv \
  --density-csv /path/to/density_1s.csv \
  --input-summary /path/to/summary.json \
  --framepng preview.png --time 60
```

## 解析データ仕様

`skills/iidx-video-overlay-analysis/DATA_CONTRACT.md` が正本です。rendererはファイル名だけでなく、各JSON/CSVの必須キーに依存します。

特に重要な式:

- `EXスコア = PGREAT * 2 + GREAT`
- `判定済みノーツ = PG + GR + GD + BD + PR`

## 注意

- 入力イベントは光学抽出による推定であり、実打鍵ログではありません。
- 手元解析はMediaPipeの検出精度に依存します。
- HUD数値はOCR/テンプレート抽出のため、最終リザルト画面との突合が必須です。
- 大容量の元動画や完成動画はrepositoryにコミットしない方針です。examplesには小さな解析データと代表画像だけを置きます。

## License

MIT
