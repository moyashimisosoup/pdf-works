# 番号認識拡張・漢数字対応の先行調査（2026-12-11 JST）
## 優先順位
P0: 数字0〜9用MNIST-12の初期同梱、モデル指定なし、完全ローカル、全件確認、原本保全。以前の検証済みhashを固定。公開はモデル帰属・条件と追加runtime再配布審査後。
P1: 確認欄のアラビア数字、全角数字、漢数字、混合表記を同じ整数へ厳格に正規化する（実装済み候補）。範囲1〜9999/利用者指定上限、重複停止。十二→12、二十3→23、三→3、３→3。OCRでの漢数字読取りはまだできない。
P2: 漢数字画像のOCRを独立評価（必須でない理想機能）。見本と既存番号ROI・印刷除去・ローカルレビューを利用する。
## 先行例
- Smarky https://smarky.jp/manual/4417/ は番号欄設定、OCR、結果訂正、数字順並び替えの実製品。漢数字対応/内部実装/再利用許諾は未確認。
- pexams https://github.com/OscarPellicer/pexams は手書きID認識付き答案処理のOSS参考候補。既存答案PDFの混在漢数字順ソートは確認できず。
- RapidOCR https://rapidai.github.io/RapidOCRDocs/main/en/model_list/ と https://rapidai.github.io/RapidOCRDocs/latest/en/model_licenses/ : PP-OCRv5/6などのONNX配布と登録モデルApache-2.0の明示、辞書等の非モデル資産は別条件。既存ONNX Runtimeで番号欄だけの文字列認識を試す第一候補。正式採用時はregistryの不変版、model hash、対応辞書、前後処理、告知と配布サイズを確認。まずPP-OCRv5_mobile_recを比較（日本語・簡体繁体漢字・英語、手書き対応）。実答案の精度は未測定。
- OpenVINO handwritten-japanese-recognition-0001 https://docs.openvino.ai/2024/notebooks/handwritten-ocr-with-output.html : 手書き日本語特化。https://github.com/openvinotoolkit/open_model_zoo/issues/4052 で2026-09-01 collaboratorがxml/bin Apache-2.0と回答。学習データ条件・追加runtime・ONNX変換・実ROI精度は別確認。
- NDLOCR-Lite https://github.com/ndl-lab/ndlocr-lite : 2026-11-24 ver.2公開、CC BY 4.0表記、DINOv3等の追加条件。全ページOCR一式の導入は過大になりやすく、認識器単体利用を比較。PyPI初回全体モデル取得は約157MB。手書き漢数字の精度未検証。
- ETL https://etlcdb.db.aist.go.jp/download2/ : 約120万文字画像、利用・原データ再配布の条件あり。専用学習なら学習済み重みの再配布条件を別途確認し原データを同梱しない。LT8/japanese-handwriting-onnx https://huggingface.co/LT8/japanese-handwriting-onnx は単文字ONNXの研究候補、ETL学習由来、連続文字には分割必要。現行条件を照合するまで採用しない。
- Kanjize https://pypi.org/project/kanjize/ はMITの文字列数値変換（画像認識ではない）。多数の位に対応する汎用品。本機能は範囲が小さいため、既存順序処理への厳格な独自小型parserで対応、コード借用なし。
## 評価設計
- 既存MNISTルートを維持し、次段階で文字列認識器を選択/比較。数字だけ/漢数字だけ/混在のモードを評価し、候補相違や曖昧な一/1、三/3、十/交差する筆跡を保留。許可字種を狭めるだけで無理に推定しない。
- 合成見本に 1〜40、全角、漢数字、同一番号異表記、欠番、重複、空欄、罫線干渉、方向ずれ、接触文字を混ぜる。独立した筆者の同意済み人工筆跡で評価し、正解率・保留率・誤認識率・40枚処理時間・手動確認時間を別測定。実答案は端末外に出さない。
- 正規化後の整数で並び替え、原画像表示と認識文字列、数値を並置。訂正→再確認。欠番を勝手に埋めず、重複は止め、原本を上書きしない。98%は目標で現時点の実測ではない。P2がP0の公開を妨げない。
