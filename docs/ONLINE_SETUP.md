# PDF Works オンラインSetup 評価候補
- 本体と独立した小型のWindows x64 .NET Framework 4.8 WinForms EXE。Python、Qt、認識モデル等をSetupに同梱しない。Windows 10/11 x64の.NET Framework 4.8環境を初期対象とする。新しい本体のライセンス・公開ゲートは従来のまま。
- APIの公開済み prerelease vX.Y.Z-preview の最大数値版（5.0.10以上）を選ぶ。Setup専用タグ・Draftを対象外。GitHubの固定URL、HTTPSホストallowlist、同一配布元のdigest・チェックサム・サイズ、既存アップデーター互換ZIPレイアウト、試験起動を検証。発行元署名ではない。
- 新規導入専用。%LOCALAPPDATA%\Programs\PDF Works を固定入口とし、本体の既存updaterが %LOCALAPPDATA%\PDF Works\versions へ更新する。設定、PDF、managed版、既存導入先には触れない。既存配置がある場合はアプリ内更新を案内。既存のインストールに対する再導入・任意配置・アンインストール登録は未実装で、正式採用前の課題。ショートカットは既存を上書きしない。
- 最新確認後に版とサイズ、未署名であることを提示。ダウンロードと展開はワーカー。キャンセルは通信/展開中に確認し、試験起動中は終了まで待つ。試験起動を強制終了しない。中断で残る可能性のある一意のstageは既存アプリと区別。プロキシは次の版でWindowsの設定に従う（末尾の項を参照）。
- CIでコンパイル、選択/URL/ZIP拒否、公開Releaseから認証なし取得、実EXE試験起動、リンク、再実行時の占有拒否、データ保全を試す。未署名、実機未確認。App Factory共通kit正式版の導入ではなく、個別の評価実装。PR #22のオフラインSetupとは別であり、旧安全性チェックの拒否を迂回しない。公開は検証と配布条件確認後。

## 1.0.0 公開候補
PR #24の747bb535で [CI](https://github.com/moyashimisosoup/pdf-works/actions/runs/48211046719) 成功。Setup 29,696 bytes、公開Releaseの認証なし取得、チェックサム、展開、試験起動、リンク、占有拒否・利用者データ保全を実測。最終候補ではファイルバージョンと試験起動タイムアウト時のstage保持を追加し再試験。Setup本体はOS提供の.NET Frameworkを使用し追加ランタイムを配布しない。Appの配布ゲートには触れない。
公開は main の専用承認マーカーを追加したpushだけで、Setupの再ビルド・実公開ZIPによるインストール試験・SHA256・厳密なソース参照・AGPLライセンスの同梱を確認して別タグ setup-online-v1.0.0 へ行う。同タグ上書きなし。Setupはプレビュー版のみ対象。ユーザー実機のGUI・再導入・アンインストール登録・配布元署名は未完了。

## 1.0.1 起動アイコン
本体と共通の独自デザイン（赤い角丸タイル、折り返し付き白い書類）をSetupのPEアイコンと画面に組み込む。新規導入時にインストーラー所有のPDFWorks.icoを固定入口へ追加し、StartMenu/任意Desktopリンクがこれを参照する。既存フォルダ/リンクには上書きしない。既存アップデーターの管理版パッケージは変更しない。Setupは1.0.1、既存1.0.0はそのまま保持。新しい本体リリースが公開されるまでは旧本体EXE自体のアイコンは変わらない。署名・実機は未検証。

## 2026-12-10 公開Setup再検収
Setup 1.0.1の公開EXEを固定SHA256で取得し、実公開v5.0.13を導入、全同梱ファイルを独立取得した公開ZIPと照合するCIを追加。公開Setup/本体の改変、再配布、署名や信頼ストア変更はしない。既存導入先拒否、ショートカット、ユーザーデータ保全、実EXE版smokeを再検証する。次回公開版への検証対象変更は明示的なpin更新が必要。Smart Align候補は別PR、実機未検収。

## 1.0.2 独立復旧候補
初回専用制約を変更。正規1.0.1レイアウト（固定Programsリンク・同一ICO・runtimeフォルダ）または登録と所有receiptで既存導入を照合。最新版を別stageでハッシュ/試験起動検証後、旧本体をGUID付き別名フォルダへ保全して切替、移動失敗時に復元。既存アプリ本体を実行せず修復できる。同一版可。管理版名と登録版による降格防止。HKCUに独立メンテナンスEXEとアンインストール入口を登録。削除は保守的な隔離方式（旧本体・管理版・設定・メンテナンスEXEを保持、容量完全回収なし）。旧1.0.0未登録/独自配置、offline復旧、電源断復旧、実機は未対応/未検証。所有不明先・無関係リンク・異なる登録・reparse拒否。配布審査の追加条件は継続。
## Setup 1.0.3 candidate (not released)
Checks exact runtime requirement marker from verified archive before changing active installation. Requires the tested Microsoft VC v14 x64 14.52.37029.0 or newer if the marker is present. Official download guidance only; user installs prerequisite separately. Existing v5.0.17 packages without marker remain supported. Smoke failure preserves existing installation; no automatic elevation or download/execute of third-party runtime. See docs/SYSTEM_RUNTIME_EVALUATION.md. No claim of minimum compatible version or clean-PC test.

## プロキシへの対応（2026-12-26、未公開）
Setup 1.0.3までは、Windowsのプロキシ設定を使わずに直接接続していた。次の版では、手動設定、自動構成スクリプト、自動検出のどれでもWindowsの設定に従う。通信先の制限、HTTPS、サイズとSHA-256の照合は変えていない。Windowsの認証情報は送らないので、認証が必要なプロキシには対応しない。その場合は、ZIP版の利用を案内する。版番号は公開の準備をするときに上げる。実際のプロキシ環境では未確認。

## 古い本体の片付け（2026-12-27、未公開）
修復・更新・削除のときに別名で残した本体（`.pdfworks-backup-…` と `.pdfworks-uninstalled-…`）を、Setupの画面から削除できる。自動では削除しない。対象は、配布物とSetupが置いたファイルだけが入っているフォルダーに限る。ほかのファイルやリンクが1つでもあるフォルダーは残す。削除は元に戻せないので、個数と容量を示して確認する。PDF Worksの起動中は実行しない。
