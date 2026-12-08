# APP-005 Workspace Redesign — 設計正本候補 v0.1（2026-12-08）
状態: ユーザーの実装開始指示に基づく採用方針。詳細寸法・新規機能の受入は段階的に確定。起点 main ec53a8af2527e07824a25a5998c1d5391a8e3106 / v5.0.1-preview。
既存 SPEC_V5, UI_DESIGN, ARCHITECTURE, PERFORMANCE, ROADMAP, KEYBOARD_SHORTCUTS と併読し、本計画により次期開発順を更新する。版番号は公開時に決定。現行のEXE、AGPL-3.0-only、Qtネイティブ、spawnワーカー、元ファイル非上書き、オフライン編集を保全。

## 1. 目的・範囲
組む（ページ整理）、整える（形状・画質）、照合する（A/B）、取り出す（抽出・ROI）、仕上げる（保存・変換・印刷）。独立アプリを増やさない。高度な本文編集、クラウド共同編集、電子署名作成は対象外。OCRは後期。
## 2. ワークスペース
Windows標準タイトルバー、メニュー28、ツールバー52、モード切替36、ステータス32論理px目安。1440x900基準、左200（120–320）、右280（240–360）、中央優先、間隔8–12。左右QSplitter/折畳み、1200以上両側、900–1199右収納、900未満必要時展開。560x440最小幅の既存目標は操作到達性を確認し、横溢れ禁止。125/150% DPIも確認。
- ページ編集: 左サムネイル、中央紙面、右は回転・傾き、トリム、用紙配置、画質、情報の折畳み。表示倍率・ページ番号・選択数・保存状態・処理進捗は下部。
- ページ一覧: 同一モデルのグリッド（小中大、可視範囲描画）、複数選択、挿入・移動・複製。ダブルクリックで編集へ。
- 比較・照合: A調整、B固定。既存別ウィンドウを保持し、最大化/F11など精密作業に必要な空間を確保。将来メインと共通UI。並列/重ね、表示倍率・A物理倍率を分離、差分色表示・基準ページ選択・傾きはR3で検証。A/B各1組、出力Aのみ、既定は同一変形全Aページ。B先頭ページを出力寸法の基準とする現行仕様を当面保全。
- ROI: ページをトリミング（紙面表示範囲）と共通範囲切り出し（画像/一覧PDF）を分離。ROIギャラリーの順序/除外は文書本体と別。
- 出力: PDF、画像、分割、一覧PDF、容量最適化、印刷。対象=全体/選択/範囲。通常保存は直接アクセス可能。

## 3. 操作体系
File: 新規、開く、追加、保存、別名、印刷。Edit: Undo/Redo、切取/コピー/貼付/複製、選択。View: 編集/一覧/比較、パネル、拡大、全画面。Page: 挿入/差替/削除/移動/逆順/回転/白紙。Process: 傾き/トリム/用紙/画質/A-B。Output: 抽出/分割/画像/ROI/一覧/最適化。Help: ガイド/設定/更新/版情報。
共通Action registry（ID、ラベル、アイコン、ショートカット、対象、enable条件、実行）を使用し、処理を複製しない。
クリック単独、Ctrl追加解除、Shift範囲、Ctrl+A全選択、Ctrl+Shift+A解除。現在ページ/選択/フォーカス/アンカーは独立。右クリック未選択ならその1枚、既選択なら集合を保持し、対象枚数を表示。「このページだけ」は明示的に用意。既存の単一ページ右クリックは移行時に壊さない。
Ctrl+N/O/S/Shift+S/Z/Y/Shift+Z/X/C/V/D/P、Delete、F11、Escを文脈別に割当。テキスト入力の標準操作を奪わない。Ctrl+Fは検索導入時。
ドロップ: 空画面=開く、一覧途中/末尾=挿入、中央=開く/追加確認、A/B欄=該当側。複数ファイル順確認。切取/貼付はアプリ内参照、複製は独立ID、貼付は現在直後、全ページ削除禁止（空の新規文書は別状態）。差替・白紙・逆順。奇数偶数/交互挿入は後期。

## 4. 精密操作（先行実装 P0、R1にも適用）
- 通常ビュー: Ctrl+ホイールは連続倍率、ポインタ周辺を固定。通常ホイールはQt標準のスクロール。Shiftホイール横スクロールは将来の共通操作候補。矢印はビューにフォーカスした時に表示移動、一覧では選択移動。数値入力中は入力欄の操作が優先。
- A/B重ね: 左ドラッグ=Aのみ位置変更、中央ボタン/Space+左ドラッグ=表示移動（Bや出力位置は不変）。矢印=Aを0.10mm、Shift+矢印=1.00mm、Ctrl+矢印=0.01mm。キー押しっぱなし可。0.01mmの入力精度と±100mmの範囲を維持。Ctrl+ホイール=表示のみ、Ctrl+矢印と混同しない。倍率の微調整は既存0.1%刻みを維持。
- 拡大: ホイールのdeltaを指数倍率に変換、1ノッチ約1.10倍、微小deltaも連続反映。通常ビュー50–300%、重ね50–600%（既存範囲）。倍率値の直接入力/スライダー・プリセットは将来共通化。現実の描画は連続値で計算し表示値の丸めで操作を失わない。100%の意味は通常ビューの現行倍率と重ねの全体フィットを区別。表示倍率はPDF出力に無関係。
- 拡大/縮小時はカーソルの下の紙面座標を保持（スクロール端・全体が収まる時の制約あり）。ウィンドウ変更時は中心付近を保つ。最大化と戻す、OSの最大化ボタンも利用可。F11で全画面/復帰、Escで全画面解除。画像の補間を滑らかにし、A/Bの操作中にはPDF再描画を要求しない。
- A/Bは低負荷初期画像（幅1050、高さ1600上限）、180%以上の拡大が200ms継続すると別ワーカーで同一ペアにつき1回だけ高精細画像（幅2400、高さ3200、約390万画素/枚上限）を取得。画像差替では紙面座標、倍率、位置、同意チェックを維持し、古い応答を破棄。初回実装ではこの2段階の描画を採用し、可視範囲のさらなる高解像度化は後続候補。画像自体にない情報は拡大で復元しない。
- 表示と編集操作の区別を常に表示。操作中にBを動かさない。Aの座標・数値欄・保存値を一致させる。ドラッグの開始点から累積移動を計算し、各イベントの丸め誤差を蓄積しない。操作を解除しても原本不変。

## 5. ページ編集モデルと出力
SourceRegistry（source_id、読取元、種別、検証情報）、PageInstance（instance_id、source_id、source_index、回転、傾き、crop、paper、placement、image_adjust）、DocumentSession（順序、選択、履歴、保存revision）。複製は新ID、原本参照は共有。画像/白紙も同じインターフェース。既存の一原本モデルはアダプタで段階移行。元原本が変更/消失した場合は出力を中止し明示。
コマンドごとにUndo/Redo（初期100、ドラッグ1回=1操作、選択や表示は除外、新規編集でRedo破棄）。共通 immutable snapshot から描画・出力。ワーカーへPDFオブジェクトを渡さずID/パス/数値だけ。複数原本を開く数に上限、画像LRU 64MiB目標、全頁フル解像度禁止。
変形順: 元向き→90度回転→傾き→トリム→用紙寸法/配置→必要時画質補正→出力。PDF pointとmmを基準。範囲座標はどの段階の紙面か明記。傾きは用紙に収める（現行）、原寸・用紙拡張、原寸・固定用紙の3案。回転/トリム/用紙のプレビューと出力の幾何一致を試験。
用紙A3/A4/A5/B4/B5/任意（BはJIS）、縦横、余白mm、中央/任意位置、原寸/fit/幅/倍率。画質補正は画像化と文字情報喪失を警告。CropBoxは秘匿処理でない。
文字/ベクター維持優先。注釈/フォーム/リンク/しおり/添付/署名を事前判定し、保持不可の場合は拒否または明示同意の表示固定コピー。署名付き加工は当面拒否。原本・既存出力非上書き、出力先同一ディレクトリの一時ファイル＋検証＋既存publish_new_file。全体保存のみ保存revision更新、部分出力は未保存解除しない。エラー後編集状態保持。自動保存・履歴のディスク常駐は当面なし。

## 6. デザイン規則
既存Soft Outline #FCFBF7 / #351F39 / #726A95 / #709FB0 / #A0C1B8 / #D8D0D4。新候補 #E7E3EF 選択面、#E8E6E5 紙面背景、#AB535B 警告。ボタン34–38px、ツール32–36、角丸8–12、パネル12–16、余白12、本文13–14/補助12px目安。Zen Maru Gothicとフォールバック、ウェイト設定維持。ツールバーは平坦、主要確定ボタンのみ浅い立体感。既存16アイコン・圧縮Bを維持。追加候補: 追加、結合、複製、差替、切取、貼付、白紙、Redo、手のひら、全体表示、左右パネル、明るさ、コントラスト、用紙、検索、印刷、画像、設定、情報。新規図柄は共通IDで管理。
## 7. 段階と受入
P0 精密操作を先行（通常ビューCtrl+wheel、A/B連続ズーム・キー・パン・最大化・全画面）。R0本書・主要4画面モック/寸法決定。R1 UIシェル/共通Action/グリッド、既存全機能移設。R2 独立ID/複数原本/挿入/複製/移動/切貼/差替/Redo。R3 幾何加工/用紙/トリム/A-B/ROI。R4 画像入出力/印刷/共通出力・圧縮。R5 画質/検索/番号/透かし/OCR。各段階の新機能は実装・CI・公開・実機を別記録。ユーザーPCで版間更新を確認してから次期配布の運用を確定。
性能目標は起動3秒・反応100ms・画像キャッシュ64MiB（未実測）。人工40/100ページ、DPI125/150%、狭幅、オフライン、USB、元原本ハッシュ、ページ数/順序/変形、Undo/Redo、ワーカー異常、保存失敗を変更に応じ確認。学校資料は外部送信しない。実機確認はCIとは別。P0は出力計算を変更せず、入力イベントとプレビューに限定。

### R2 candidate implementation (2026-12-08)
Stable instance IDs and bounded Undo/Redo; duplicate, internal clipboard copy/cut/paste, insert PDFs after current page (dialog order confirmed). Source registry uses stable flat source slots mapped to original paths and local page numbers; at most 32 sources / 10000 registered pages, metadata fingerprints checked. Render additional documents in worker only, open one extra at a time. Mixed/duplicate export builds a temporary vector-only staging PDF then reuses existing atomic Save As/extract/split; advanced annotations, links, forms, signatures, encryption, outlines and attachments are conservatively rejected for mixed/duplicate export. Original inputs and existing output protected. ROI and optimization require save/reopen for mixed/duplicate sessions. File-level metadata is not preserved in assembled PDF. No claim of full R2 acceptance: replacement/blank/reverse and native drag-to-position remain future; CI and user acceptance required.

R2 follow-up: current-page replacement by ordered PDFs, same-size blank insert (worker virtual source, no persistent source file), reverse order, multiple external PDFs dropped onto an existing session, and spawned-worker mixed render/save/split tests. Replacement is one history step. Native internal drag-to-position remains pending. Source count includes virtual blank sources; ROI/optimization for complex sessions still require save/reopen. New behavior is unverified until CI.

### R3A first implementation (2026-12-08)
Separate geometry output dialog, applying to all/selected edited pages without modifying the session. Trim in physical mm after right-angle/fine rotation; cropped size or A3/A4/A5/JIS B4/B5/custom paper; portrait/landscape, symmetric margin, fit/width/actual/percentage and centered X/Y offset. Worker preview uses the exact output geometry on the first target page; explicit allow-overflow; export verifies all pages and writes a new PDF exclusively. Vector content retained, crop is not redaction. Advanced interactive structures rejected before staging. Up to 500 pages per export, no automatic application to session/history yet. A/B upgrades, direct trim handles, per-instance geometry, mixed ROI and native page drag remain future. No claim of acceptance until CI.

### R3B visual manipulation
Two canvases: source (post-rotation/tilt) with dimmed outside area and drag-to-select retained rectangle, output with drag-to-translate, on release synchronize millimetre inputs and regenerate exact worker preview. Numeric changes invalidate reviewed export; source changes clear source preview. Reset crop/center buttons. Drag ghost is approximate, actual output is validated by worker; no redaction. First target only; separate Save As workflow unchanged. Native corner handles and per-instance history remain future. CI required.

### R3C session geometry (candidate)
Immutable per-page geometry configuration, apply or clear with one Undo step; duplicate and clipboard inherit settings. Existing config loads when reopening geometry dialog; applying to multiple pages replaces settings after first-target preview and worker validation of dimensions/original structures. Main viewer/thumbnails and Save As use same worker transformation; extract/split integrate geometry when existing fine-tilt limitations allow. Original/nonprocessed pages remain unchanged in geometry output, no overwrite. Geometry is after rotation/fine; to change those angles, clear geometry first. ROI/optimization remain save/reopen-only for complex geometry; corner handles, native page drag, performance tuning and user acceptance pending. Worker currently generates transformed one-page PDF for each render request, not cached; measure before claiming performance. Separate target-only Save As retained. Metadata and advanced PDF structure restrictions unchanged. CI required.

R3C follow-up: session staging checks serialized page count, dimensions and rotation; worker test compares exact rendered RGB bytes to saved output, validates every target including a smaller second sheet, verifies extraction/group split, source bytes unchanged. Fine-tilt extraction/split restriction is also enforced in action handlers. CI pending.

### R4A image I/O candidate
File > Images to PDF: ordered PNG/JPEG selection, move/remove, A3/A4/A5/JIS B4/B5 or pixel-size/dpi paper, auto/portrait/landscape, margins; one image per page. Output > PNG/JPEG: all/selected/inclusive range, 96–600 dpi, JPEG quality, current edited order and geometry/fine rotation. Worker-only processing; exclusive same-directory publication, rollback created images on normal failures, existing files untouched. Limits 500 pages, 30M pixels/page, 500M aggregate; image input 32MiB/file, 256MiB aggregate. Input decoder may allocate before pixel limit; no automatic EXIF orientation, multipage TIFF or print yet. PDF-to-image is rasterization, not original image extraction. Conversion does not change the session. Native printing and full unified output center remain R4B/C; CI required.

R4A follow-up: PNG IHDR and JPEG SOF dimension preflight before native image decoding; reject oversized inputs and mismatched decoded dimensions. No claim of protection against every malformed image/decoder vulnerability.
