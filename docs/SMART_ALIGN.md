# APP-005 Smart Align / 答案自動整列 S0–S2 PoC
2026-12-08。ユーザー実装承認済み。main 6d8a9467c7b67b20456f5ab0f675c3f3fc21ba99 を起点とする独立ブランチ。本体のR5、配布、アップデータと競合しない。WORKSPACE_REDESIGN、AGENTS、ROI、ALIGNMENT_PAIRの規則を継承する。

## 受入と範囲
原本PDFまたは見本ページで固定印刷部のアンカーを4–12個指定。番号欄の筆跡はアンカーに含めない。最後のアンカーは独立確認用。初期PoCはグレースケール画像・同一書式・類似変換のみ。0/90/180/270度と微小回転、XY、等方倍率を候補として返す。角度・尺度・対応点分布・照合スコア・方向候補差を制約し、曖昧なら保留。数値は未校正の暫定閾値。補正提案は自動適用しない。手書き数字は補正後の別ROIから認識し、当初は全件手動確認。
- registration.py: 局所テンプレート照合、RANSAC、独立アンカー検証、元画像→基準画像の2x3行列。比較用画像だけ生成。
- digits.py: 無罫線の数字ROI、空白/低濃度/過剰インク/分離困難を保留、MNIST入力正規化、ローカルSHA-256固定ONNXモデルCPU推論。推論器を交換可能にする。桁が接触する例・罫線除去・差分比較・連続文字認識は未実装。モデル自体は含めない。スコアは校正済み確率ではない。
- ordering.py: 明示確認済み番号だけで答案グループを順序付け、ページの同一性と内部順序を保持。未確認・範囲外・重複時は順序を確定しない。欠番は後続の情報表示とし、勝手に補完しない。

## 次段階
1. 人工PDFで回転・傾き・倍率・異書式・白紙・対称形・解答重なりを評価。アンカーの誤選択とスキャンの欠損も試験。精度指標は正解の独立ランドマークをmmに換算し中央値・P95を報告する。現在返す残差は単一の独立アンカー位置の画素量であり、全体誤差ではない。
2. 実答案は利用者PCで評価。全番号完全一致率・保留率・誤った自動確定率・方向誤り・処理時間を記録。モデルの候補を実測比較。目標98%の番号完全一致・位置P95 0.5mmは未達成/未検証。
3. PDF raster→登録行列→PDF物理座標への変換を設計。表示回転/CropBox/MediaBox/既存 geometry を考慮。出力は元内容の非破壊配置、切落し検査、既存の署名/注釈/フォーム保護、全ページIDの照合、別名保存。行列を既存幾何に写せない場合は専用出力を先行し、画像化は明示同意。
4. Qt単体試験GUI、spawn worker、進捗/キャンセル/世代ID、番号・位置の訂正、左右/重ね表示。グループ表裏、複数原本、Undo一括操作は既存セッションモデルと整合させる。正式統合はR5担当と調整。
5. 番号画像の学習保存は既定OFF、明示同意と削除、ローカル保管のみ。実答案・氏名・番号画像・ログを公開Repo/CI/外部APIへ送らない。テストは人工図形/文字のみ。

## 開発環境とライセンス
OpenCV 4.5以降の本体はApache-2.0（https://opencv.org/LICENSE/）。headless wheel、NumPy、ONNX Runtime、および同梱第三者通知・バイナリのライセンスは配布ゲートで別途確認する。MNIST-12候補 https://huggingface.co/onnxmodelzoo/mnist-12 のカードApache-2.0とREADME末尾MITが一致しないため、モデルの配布権・データ由来・固定ハッシュ・公式テストデータによる入出力確認を終えるまでモデルを同梱しない。ネットから自動取得しない。
PoC画像依存: python -m pip install -e ".[dev,smart-align]"。ONNX追加時: python -m pip install -e ".[smart-align-onnx]"。
試験: python -m pytest tests/test_smart_align_ordering.py tests/test_smart_align_images.py -q。画像依存なしの場合画像試験はskip、合格扱いにしない。
現段階はソースと人工試験の実装のみ。実モデル・実答案・Windows EXE・本体統合・配布は未確認。

## ローカルPDF検証入口（第2コミット）
python -m pdf_works.core.smart_align.pdf_probe --reference reference.pdf --template template.json scan1.pdf scan2.pdf
template.json 例（座標は見本の実際の印刷領域に合わせて変更する）:
```json
{"reference_page":1,"dpi":144,"anchors":[[0.08,0.05,0.30,0.12],[0.65,0.08,0.90,0.15],[0.08,0.65,0.30,0.72],[0.65,0.82,0.90,0.90]],"number_roi":[0.4,0.12,0.55,0.18]}
```
任意の --model / --model-sha256 でローカル推論を有効にする。数字ROIは罫線を除いた内側、アンカーは番号ROIと重ねない。JSON結果は標準出力のみに出す。番号や行列を含む結果を外部へ転送しない。PDFの表示済み回転を尊重し、画像座標と表示紙面pointの行列を別々に返す。行列は出力用PDF生座標ではない。原本への書込み、PDF出力、GUI、テンプレート自動検出はまだない。32原本/500頁、72–200dpi、1頁800万画素を上限とする。人工PDFでページ回転メタデータ、物理座標、元原本ハッシュ不変を試験する。

## S1/S2 強化・モデル評価入口
回転・尺度の複数候補による局所照合とサブピクセルピーク推定を追加。最終検証は元画像から1回の変換で生成する。人工画像で複合ずれと独立ランドマークを試験。未記入見本に限り anchors 省略時は4象限の特徴・局所一意性から基準候補を選択し、番号ROIを除外する。基準候補は必ず利用者確認を要する。反復罫線等で十分な候補がない場合は手動指定に戻す。自動候補はまだ精度保証なし。
公開MNISTテストセットを使う独立ベンチマーク: scripts/benchmark_smart_align_mnist.py MODEL IMAGES LABELS --limit 1000。MNIST-12公式モデルのSHA-256と公開データのチェックサムを固定。直接推論と実前処理経由の正解・誤り・保留数を比較。学習済み重みの配布はまだ行わない。モデルの参照元 https://huggingface.co/onnxmodelzoo/mnist-12/blob/main/mnist-12.onnx、データ https://github.com/cvdfoundation/mnist 。CIで公開データのみ利用、実行時はネット不要。

## MNIST 初回ベンチマーク（2026-12-08）
モデル/公開テストファイルSHA-256一致を確認したCI 47983897259（3b81523930141f5f373feeb947d92dfdd0ea6588）: 10,000枚直接推論 9,890正解、初期前処理 8,330正解・218誤り・1,452保留。1.441秒はLinux CI推論ループでありPDF処理速度ではない。モデル自体の動作は確認済み、実答案の認識精度は未確認。改善候補: 二値化を切り出しに限定し、グレースケール筆跡・重心・濃度を保持。全件レビューは維持し、閾値を都合よく下げずに同じ10,000枚を再評価する。

## S2/S3 review-only export
Improved MNIST run 47984109992: 8891 correct, 42 wrong, 1067 abstained, direct 9890/10000. All four CI passed on 550b0c6. Repeated public test set is a development benchmark, not an independent acceptance set.
New export.py accepts only explicitly reviewed complete page order and a schema-2 local analysis report. Source SHA-256 checked before and after export; normalized displayed rotations, uniform-scale similarity and reference paper dimensions; existing show_pdf_page and publish_new_file retain visible vector/text/image content where supported. Reject reflection, unresolved or missing pages, signatures, forms, annotations, links, attachments, outlines, output collision. Potential clipping of any paper edge requires explicit consent; not a content-aware clipping detector. No automatic application to editor or GUI. PDF metadata not preserved. Tests compare rendered geometry, order, text, source hashes and safety gates. Actual scanner precision and Windows acceptance remain pending.

## S4 review bridge
review.py returns bounded grayscale before/reference/corrected images for one page; exact vector placement shared with final export, no intermediate image files. Displays paper-edge clipping and unsupported interactive content; no auto approval. Source and reference SHA-256 checked across review. Synthetic end-to-end test exercises PDF analysis, orientation, displacement, preview, export, byte-identical preview and saved render, and original hash protection. GUI/worker connection, real model bundling, multi-digit and real scan evaluation remain open.

## S4 独立試験GUI（候補）
起動: python -m pip install -e ".[desktop,smart-align-onnx]" の開発環境で python -m pdf_works.ui.smart_align_trial。見本は未記入・先頭ページ、同一書式。番号欄内側をドラッグ、固定印刷部は自動候補または4〜12箇所を手動指定。緑枠を確認後、ページ別の補正前/後/半透明重ね合わせ、番号訂正、切落し確認、手動角度/等方倍率/XY補正、確認して次へ、全件確認後別名保存。番号順は1人1ページのみ。位置補正のみなら入力順を維持。重複は停止。参照/原本のハッシュ再確認、子プロセスで解析/表示/保存、解析の進捗・中止、保存中は中止しない。モデルは検証済みローカルMNIST-12ファイルを明示指定、モデル無しでも手入力可能。自動取得・外部送信なし。本体メニュー/共有ワーカー/配布にはまだ統合しない。複数桁評価、表裏の別書式、実答案の性能、配布ライセンス、EXE、実機操作は未完。

## S4 初期Windows検証と複数桁評価
8b7b7719e721ac9ccc3f6e81051f6d1519622a34 の独立Qt CI 47987166051 は2件合格（実spawn、番号ROIドラッグ、基準確認、2ページの番号手入力・順序変更・保存、原本不変）。実利用者PCでは未確認。公開MNISTベンチマークをLinux/Windowsの両方へ拡張し、公開筆跡を合成した1〜40番を各25件、2px/6px間隔で正解・誤認識・保留を記録する。合成データであり実答案の評価ではない。番号欄の拡大表示を追加。本体に統合する前に表裏・別書式、配布ライセンスと実機受入を確認する。

## 独立EXEの評価ビルド（公開なし）
複数桁合成MNIST CI 47987470235 は Linux/Windows 両方で一致: 2px間隔 799正解/5誤り/196保留、6px間隔 824正解/5誤り/171保留（各1000番号）。単一数字の10,000枚も8891正解/42誤り/1067保留。実答案精度とは区別する。
scripts/build_smart_align_preview.ps1 は既存公開版と別の output/smart-align-dist/PDFWorks に試験版EXEをビルドする。実spawnによるPDF読込、Qt起動、OpenCV/ONNX Runtime importをsmoke検証し、既存告知収集器で正確な依存一覧を記録する。実モデルは含めない。試験EXEは公開もArtifactアップロードもしない。対応ソース・第三者告知・配布ライセンスの確認後にのみ配布する。ユーザーが既存本体を上書きしないよう別ディレクトリを明示する。

## 独立EXE初回成功・ローカル評価への準備
90a00308a709f1b1fcc730a1f49a9877c5967367 の全6 CI合格。独立ビルド 47987778898 で Qt起動・freeze spawn・PDF読込、NumPy 2.5.5 / OpenCV 4.14.0.94 / ONNX Runtime 1.32.0 を含む実環境の告知一覧を確認した。flatbuffersの告知0件、ONNX Runtimeの告知1件であり配布監査未完。試験ビルドのみの依存固定と第三者告知の追加収集を行い、凍結EXEで公開MNIST 1枚を埋めた人工PDFの認識→補正→preview→exportまで検証するCIを追加。一般配布せず、実モデルの重みは別取得。ローカル手順は SMART_ALIGN_TRIAL_GUIDE.md。実答案評価と本体統合は未完。

## 番号欄の固定印刷除去（試験的）
補正済みROIと未記入見本ROIを比較。印刷濃度35以上の領域と1px周辺をマスクし、見本の白紙部では従来前処理を維持する。印刷が多すぎる場合や原画像との認識結果が食い違う場合は保留。印刷線と重なった筆跡も削れる可能性があるため全件目視確認を維持し、出力PDFにはこの画像処理を適用しない。実答案での精度は未検証。人工枠線・空欄・濃密な印刷を試験する。

## 試験EXEの実モデルE2Eと告知補完
86a4d8a3e1ce5ed74b7506e5ec53ca6760de7723 の独立EXE CI 47990082816 は、公開MNISTの最初の数字を埋めた180°人工PDFで、凍結spawn認識（7）、プレビュー、保存、原本ハッシュ、保存画像一致を確認して成功。ONNX Runtime ThirdPartyNotices.txt の収集も確認。FlatBuffers 25.12.19 はwheelのLICENSE欠落が上流Issue #9170で報告されているため、対応するv25.12.19の原本LICENSE（commit 7e163021e59cca4f8e1e35a7c828b5c6b7915953）と出所を第三者告知に補う。これは全依存の配布承認ではない。モデル同梱なし・公開なし・実答案未検証の条件を維持する。

## 最新main同期・最短評価起動
main 9e2196f9fe980f6c52b9a2eb14ec4b3594053a14 (v5.0.10b1) と Smart Align 2542921 をマージし、重複変更は pyproject.toml のみ。mainの版番号と既存機能、Smart Alignの任意依存を保った。main自体は変更しない。start-smart-align.cmd を追加し、別フォルダのソースZIPから初回明示同意で独立Python 3.12 x64環境を準備、以後ネットなしで起動。依存不備は停止し自動ネット再接続しない。モデルは同梱・自動取得しない。確認済み枚数の表示と次ページ番号欄のフォーカスを追加。正式バイナリ配布・本体統合は引き続き受入とライセンス確認の後。

## 40ページ級の評価・番号欄常時拡大
最新main同期後の57ae74d全6CI合格。番号欄を中央の確認入力欄の直上へ常時拡大表示し、紙面全体と番号の両方を同時に見られる。確認を有効化した時点でも番号欄をフォーカスする。Windows実GUIで切り出し表示を検証する。
公開MNIST数字を1〜40番の人工A4答案40枚に配置し、180度反転・微小傾き・等方倍率・XYずれを混在させ、144dpiで解析時間・方向・番号完全一致・保留・誤認識・独立ランドマークのmm誤差中央値/P95・PDF出力時間を測るベンチマークを追加。実答案精度ではない。40枚の処理30秒、位置P95 0.5mmの目標と別に結果を記録し、目標未達は隠さない。元データは公開MNISTと人工図形のみ。公開版・Setup PR #22・共通配布監査PR #21には変更しない。

同一試験の複数クラス処理向けに、見本SHA-256・ROI・固定基準点のみの明示的JSON保存/読込を追加。見本不一致・重複/不正矩形・サイズ上限・既存ファイル上書きを拒否。個人情報や答案の永続キャッシュは行わない。読み込んだ設定も再確認が必要。
