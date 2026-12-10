# APP-005 EXE版・アプリ内更新

## 採用した部品と方針
- KOMU desk release/app034-preview-0.1.13（4638c1f）の UpdateClient.cs、UpdatePackage.cs、UpdateInstall.cs、UpdateRetention.cs を参照し、GitHub Releasesの固定配布名、数値版比較、HTTPSホスト制限、配布digestとSHA256SUMS照合、別ディレクトリ試験起動、active.txt、管理版限定整理をPythonに移植。
- 黒部分カット自動印刷 feature/app033-m8-winsparkle-20261127（5c3dbed）の update_allowed と起動排他の考え方を移植。WinSparkle自体は署名鍵・管理インストーラーが未整備であり、今回は依存追加しない。
- PyInstallerのWindows x64 onedir版。PDFWorks.exeと_internalを一緒に扱う。利用時にPython導入不要。ソース版も引き続き起動可能。
- 初回公開版は v5.0.1-preview（5.0.1b1）。次期候補 v5.0.2-preview（5.0.2b1）はmain統合済み。実際の公開状況はReleasesを確認する。

## 個人利用の初回EXEビルド
Windowsの既存ソースフォルダでPowerShellを開き、Python 3.11+を準備して実行する。

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\build_windows_preview.ps1
```

出力は output/exe-dist/PDFWorks/PDFWorks.exe と同じフォルダの _internal。別のフォルダに丸ごとコピーして起動できる。ビルド用出力フォルダに答案・PDF・設定などを置かない。ビルド時に依存ライブラリ取得のネット接続が必要。成果物のZIPとSHA256SUMSは output/exe-package に作成する。

## アプリ内更新
- v5.0.1-previewではステータスバーの「アップデート」→「更新を確認」。v5.0.2-preview以降はメニューバー「ヘルプ」→「更新を確認」。現時点は手動確認のみ。無断通信・自動ダウンロードなし。
- 未保存編集、PDF出力、A/B比較、ギャラリーを開いているときは保留。更新処理の間はモーダル画面で他の操作を抑止。EXE版は同一Windowsセッション内で単一起動。
- 公開リポジトリ moyashimisosoup/pdf-works の prerelease vX.Y.Z-preview だけを対象に、pdf-works-windows-x64-preview.zip と SHA256SUMS.txt を取得する。GitHub APIのSHA-256 digest必須。別途の発行元署名ではなく、同一配布元の整合性検査である。
- 新版を専用LocalAppData/PDF Works/versions内に展開し、EXEを人工PDFを用いたoffscreen試験モードで起動。ZIPのパス・リンク・重複・サイズ・配布レイアウトを検査。既存版・PDFを上書きしない。
- 旧版が通常終了した後、新版を起動し、GUIイベントループに入ってからactive.txtを更新。元の手動配置EXEは削除しない。初回導入版のEXEを引数なしで起動すれば、検証済みのより新しい有効版へ転送。
- 旧版保存数はKOMU desk同様、初期値1。0/1/2/すべてを選べる。正常起動・通常終了後、管理名・マニフェスト・全ファイルハッシュが一致し、active.txtが現在版を指している場合のみ、指定数を超えた旧版を削除する。ユーザー追加/変更ファイルや未知のフォルダ、手動配置、現行/新版は残す。手動配置の元EXEは最初の入口として保持。0は手動復帰に使う管理版も減らす。
- PDF・設定（既存QSettings）・出力は更新対象外。データを送信しない。更新通信時には通常の接続情報がGitHubに伝わる。
- ネットワーク遮断・配布失敗は既存版に影響しない。新しい版の動作すべてを保証する試験ではない。

## 配布ゲート
2026-12-07にAGPL-3.0-onlyの採用をユーザーが承認。docs/LICENSING.mdに従い、実際の同梱物のライセンス告知と対応ソースの所在を確認するまで公開Releaseや公開バイナリアーティファクトは作らない。CIはWindows上でビルド・試験起動を行うがバイナリをアップロードしない。個人用ローカルビルドと一般配布を区別する。正式な署名、実配布版A→B更新、Windows実機受入は別途。公開Releaseがない時点では更新ボタンは確認できても更新の配信は行われない。

## 初回公開版のリリース手順（2026-12-07）
- 配布ビルドはPySide6 Essentials 6.12.1・PyMuPDF Lite 2.2・PyInstaller 6.22.3を使用。WebEngine・AIレイアウト分析など、使わない追加部品を入れない。依存を変更した既存環境では新しい仮想環境を用意する。
- Windows release package ワークフローは、実際のEXEをビルドし、対応する上流ソースアーカイブを取得して告知と固定URLを収集し、人工PDF試験とZIPの展開・実行確認を行う。
- 対応ソース一覧・ライセンス告知を確認してから main の workflow_dispatch（publish=true）で公開する。公開時は同一版を上書きせず、EXE ZIP、SHA256SUMS.txt、対応ソースの案内を同じReleaseに揃える。
- 初回版は v5.0.1-preview。初回導入にはZIPを展開しPDFWorks.exeと_internalを一緒に保持する。以後はアプリ内の「アップデート」から確認。署名なしのプレビュー配布で、WindowsのSmartScreenが警告する場合がある。
- 公開版の実際のダウンロード・旧版から新版への切替・利用者PCでの受入は、CIのZIP検証とは区別する。

初回 v5.0.1-preview は公開承認済みのため、main に専用ファイル release/approved-v5.0.1-preview.txt を追加したpushのみでも配布CIを起動できる。内容と実行版が v5.0.1-preview に一致し、同一mainコミットのビルド、ソース一覧、全試験、ZIP検証、4配布ファイルの配置を確認した場合のみ公開する。v5.0.2-preview は同版専用の release/approved-v5.0.2-preview.txt で同じ公開ゲートを起動する。以後の版は明示的な workflow_dispatch（publish=true）または版を限定した承認マーカーを採用する。通常のmain更新は公開を起動しない。

## v5.0.4-preview 更新確認の停止対策（2026-12-08）
利用者報告：更新確認ダイアログから復帰できない。旧版は新版なし分岐を持つが、通信が返らない限り閉じられず、確認全体の期限なし。読み取り専用の確認をQThread所有のモーダル処理から分離。キャンセル・Esc・×で即時復帰、20秒で確認画面を終了、結果が遅れても画面やアプリ状態を変更しない。放棄した通信スレッドを待たず、同時通信は最大2。ネットワークを強制停止する保証ではない。ダウンロード・検証・切替処理は従来通りで別工程。公開・実機受入は別記録。

## v5.0.13 候補の更新受入
PR #28では公開v5.0.11→v5.0.12の取得、展開、試験起動、マニフェストまでは成功したが新版ウィンドウ検出がタイムアウト。原因未確定。短縮パスと正規パス表記の差を許容する安全な同一性判定を追加し、最終配布ZIPを使うゲートを追加。公開済みv5.0.12の実EXEを起動し、候補のバイトをローカルの配布ZIPから供給、実stage・新EXE activation・active pointer・通常終了・旧版/人工データ保全を確認する。新候補は未公開なので通信試験の対象は旧版のみ。旧版の更新ボタン自体を押す試験ではない。利用者PC受入は別。

## v5.0.12 更新停止時の復旧（2026-12-09）
16:29 JSTに公開済み。短い日本語の案内、実測ダウンロード/展開の百分率、工程名、経過秒、中止/×、無応答120秒・全体20分のUI期限を追加。中止時は遅れた処理からactive.txtを切り替えない。既存の通信や試験起動が終了するまで再試行を保留する場合がある。旧版にはこの対策が存在しない。
- 旧版の更新が停止する場合は、PDF Worksを終了し、[v5.0.12の公開Release](https://github.com/moyashimisosoup/pdf-works/releases/tag/v5.0.12-preview)から更新ZIPとSHA256SUMS.txtを取得して照合する。新しいフォルダに展開し、PDFWorks.exe と _internal を一緒に保持して起動する。既存フォルダ・設定・PDF・versions/active.txtを手動で書き換えない。新しい入口から起動し、必要に応じショートカットの対象を新しい入口に変更する。初回Setupは既存導入先を上書きしないので復旧用の再インストール機能ではない。
- 配布版の更新試験を scripts/verify_published_update.py で追加する。実公開v5.0.11とv5.0.12を認証なしで取得、旧EXEを起動しソース版の同じstage関数で新版を展開、凍結EXEのactivationを検証する。旧EXEの更新ボタンを自動操作する試験ではない。ユーザーPCの停止箇所・操作・更新成功は別途確認が必要。署名未整備。

## PR #28 再検証（2026-12-10）
旧run 48254953072 のログでは旧版ウィンドウ検出、metadata→readyまで成功し、新版ウィンドウ検出でタイムアウト。Muse e8c20d8の版付きタイトル照合と60秒診断を維持。新版は公開済みv5.0.12のバイトをそのまま使用する。mainの候補試験はv5.0.12→v5.0.13成功済みだが、今回の歴史的遷移と区別。実機未検収。

再実行48468906470もmetadata→ready成功後、新版自身が「更新起動エラー」を表示したことを確認。エラー本文はQtの子ウィンドウ文字列取得では得られず、厳密な原因は未確定。5.0.12の既存コードは解決済み実行ファイル親とLocalAppData由来のrootの文字列比較を使用するため、隔離CI用一時フォルダを作成時から正規パスに統一し、比較の前提を出力して再検証する。公開済みEXEとハッシュ、起動・pointer・保全の合格条件は変更しない。この歴史的試験の結果は別名パスや全利用者PCでの成功を保証しない。5.0.13で同一ディレクトリ判定を修正済み。

48469225232では一時パス表記の差を実測（canonical spelling differs=True）。正規パス環境で旧公開EXE→新公開EXEの起動、pointer、正常終了、元ファイル・人工データ保全に合格。後続のUI回帰試験の依存導入だけがHatchのOFL.txt重複収録で失敗したため、既存Windows UI CIと同じeditable installへ揃える。パッケージのwheel設定自体は今回の対象外。
