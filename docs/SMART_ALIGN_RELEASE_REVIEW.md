# Smart Align v5.0.11 配布候補の確認
- 基準: cd81431の全6ワークフロー7ジョブ成功。通常EXEの更新ZIP展開・公開MNIST実モデル・出力・原本照合・AF-Windows監査・更新回帰試験成功。
- 追加依存は固定バージョンのNumPy 2.5.5、OpenCV headless 4.14.0.94、ONNX Runtime 1.32.0、protobuf 7.36.2、FlatBuffers 25.12.19。実配布モデルなし。独立版の告知収集処理を共有。
- cd81431のネイティブ一覧には未使用動画I/OのFFmpegプラグインがあったため、候補では当該ファイルを除外し、残存チェックと実モデル再試験。動画機能は提供しない。告知は維持する。
- release_source_noticesにPyPI sdistのハッシュ確認、OpenCV/ONNX Runtime/FlatBuffersの確認済みコミットへの固定リンク、追加告知・ネイティブ一覧・NumPy構成を追加。Upstream archiveはwheel内の全ネイティブ部品の厳密な対応ソースの証明ではない。OpenBLAS等の告知、wheelの構成、ネイティブのライセンスをレビューすること。モデルの再配布条件は未確定なので非同梱維持。
- 最終release ZIPを通常更新と同じ方法で展開し、実モデル試験を再実行する。PR #23の監査工程と併用予定。PR #22のSetupは独立、現行版の安全性修正未完。
- 既存v5.0.10公開物は変更しない。v5.0.11は候補バージョンのみ。配布承認マーカーは未作成。正式公開は最終CI、配布条件の確認後。

## 2026-12-09 10:49 JST 配布判断
- d968bf9 全8実行ジョブ成功、PR publishは正常にskip。release prepare #48198931391: 最終ZIP 126003958 bytes, SHA-256 f8c99cf07684c05b9f10d7a5f37efbc7351a479bbe67db00d0343d9067d1a321。FFmpeg DLL無し、モデル無し、追加ソース告知と最終実モデル試験成功。
- 実ファイルに numpy.libs/msvcp140-a4c2229bdc2a2a630acdc095b4d86008.dll を確認。Microsoftの再頒布条件はVisual Studioのライセンス条項に従う。ファイル名変更済みDLLの扱いはMicrosoft Learn Q&Aでも確定的な回答なし：https://learn.microsoft.com/en-us/answers/questions/5982007/is-renaming-an-unmodified-visual-c-runtime-dll-all 。配布条件：https://learn.microsoft.com/en-us/visualstudio/releases/2026/redistribution 。禁止と断定するものではないが、当該ファイルの再配布根拠を確認できないため、公開マーカーは保留する。
- NumPyの構成はOpenBLAS 0.3.34.237.2。追加依存の実際のネイティブ部品と告知の照合を続ける。通常の技術検証は成功している。
- 本人用評価はソースZIPを取得・展開し、start-pdf-works-local-preview.cmd で同じビルド手順を自分のWindows上で実行する。Python 3.12 x64、初回ネット接続が必要。利用条件は各自確認。ローカル生成物は第三者へ再配布しない。既存の公開ZIPやインストーラーは変更しない。

### 代替構成の検証
PyPIの固定済みNumPy 2.5.5 sdistをハッシュ照合し、MSVCで外部BLAS/LAPACKなしの内部フォールバック構成をビルドする実験を追加。既定のホイール構成をまだ置換しない。公式のビルド選択肢 https://numpy.org/doc/stable/building/blas_lapack.html を使用。名称変更済みMSVCP DLLとOpenBLAS DLLの非同梱を確認し、通常EXE・公開モデル・40枚性能・回帰試験・AF監査を比較する。標準のVisual C++ランタイムの再配布条件は引き続き確認。モデルや実答案、実験EXEを公開しない。

## 2026-12-10 再統合候補 v5.0.14
main 66eea65（v5.0.13 UI/更新改善およびPR #28受入統合）と旧Smart Align HEAD 2f0c1d9を統合する。前回3ジョブの失敗はbuild_windows_preview.ps1の正規表現末尾の置換による構文崩れ。mainの正常なビルドを土台に再構成。固定依存・アイコン・FFmpeg除外・SourceNumPy時の外部BLAS/改名MSVCP不在検査・モデル非同梱・最終ZIP実モデル・版間切替を維持。既存公開Setupは公開済み数値版を取得するため、新版は配布審査完了後のみ対象となる。公開承認マーカー無し、手動公開にも承認マーカー必須。AFのローカル署名adapterは本人用評価専用、正式provider未確定。署名済み公開を装わない。PR #23の最終ZIP監査と同等のピン固定ステップを候補に追加（PR #23自体は未変更）。

## 2026-12-11 配布候補の再統合と正式署名のゲート
- PR #32 で main e15fab5885c0dd78654ea3f56f5054b2786b7750 を同期（16f4fa9b0463ded0d4c035630f649cb6a507f6cf）。公開Setup受入試験を保持。
- 3a30e475f791f85ec280a14e6de88209d9515078 で通常の release prepare を -SourceNumPy に変更し、全ネイティブファイルの相対パス・SHA-256・サイズ・バージョン・署名状態・署名者を source-review artifact に追加。既存の対応ソース収集、最終ZIPの実モデル、更新受入、AF監査を維持。新HEADのCIと実際のinventoryは未確認。技術候補の選択であり配布承認ではない。
- Microsoftの再頒布可能リスト https://learn.microsoft.com/ja-jp/visualstudio/releases/2026/redistribution とライセンス条件 https://learn.microsoft.com/ja-jp/cpp/windows/redistributing-visual-cpp-files に、実際の標準VCランタイムのファイル名・出所・版・適用ライセンスを照合する。署名・ハッシュだけでは再配布の許諾にならない。OpenCV/ONNX等も対応ソース、同梱物、告知を確認する。
- SignPath Foundation https://signpath.org/terms はOSS候補だが全構成の適格性、公開実績、信頼できるビルド、MFA、担当・手動承認、署名ポリシー、アンインストール案内と製品メタデータが必要。申請・承認・証明書取得は未実施。自作PDFWorks.exeおよびSetup.exeのみを署名対象候補とし、第三者DLLを自分の証明書で署名しない。App Factory #36 と共有し、本人用自己署名は正式配布と分離する。署名後に再パッケージ、ハッシュ確定、署名/更新/Setup検証を行う。モデル非同梱・公開承認マーカー無しを維持。

## 2026-12-11 モデル同梱の方針変更
v5.0.18の統合PR #42 31643ea 全8CI成功（モデルなしの前候補）。新候補ではMNIST-12の固定bytesをビルド時だけ取得し、標準モデルとして同梱する。元README SPDX MITとHugging Face Apache-2.0表記を両方保全し、原本ライセンスと出所・ハッシュ・未解決の帰属をオフラインで閲覧可能にする。実公開は既存ゲートに加えモデル再配布レビュー専用マーカーを要求。モデルの権利範囲/帰属、MNIST学習データ由来、追加native runtimeの再配布根拠、正式署名の課題を隠さない。認識モデル付き新HEADはCIで再検証。漢数字OCRの調査は SMART_ALIGN_NUMERAL_RESEARCH.md。

## 2026-12-12 release decision (APP-005)
Owner approved the existing public preview/update channel without a separate personal channel; no proactive general announcement. #43 merged into #42; #42 merged into main at 130f2e4a6bad6379a1007e2ac2bffcc99171c436. PR head 7b01c926, all 11 workflows successful. Final candidate run 48938705334: 285 regression and 25 updater tests passed; exact archive 117517274 bytes, SHA-256 28596cf903c90264e4321e7bda085ab7a8972346e9615c4c32fbe9509ce9380b, model hash verified, 26 app-local CRT copies removed, external system runtime required, update and exact package/AF audit passed. Native provenance comparison run 48938705330 used an earlier source-review artifact; it is not the final archive evidence. The final package itself passed native exclusion and source notice checks. See third_party/smart_align/mnist-12/PROVENANCE.md for bounded redistribution review: retain MIT and Apache notices and all available original attribution, exact unmodified hash only, no dataset redistribution. No formal legal opinion, formal code signing, or clean Windows user PC acceptance; do not claim these. Main release workflow must rebuild and pass all gates before publication. Setup 1.0.3 is separately approved in principle, but its publication marker follows verified app release. Do not overwrite existing public assets.
