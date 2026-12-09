# PDF Works オンラインSetup 評価候補
- 本体と独立した小型のWindows x64 .NET Framework 4.8 WinForms EXE。Python、Qt、認識モデル等をSetupに同梱しない。Windows 10/11 x64の.NET Framework 4.8環境を初期対象とする。新しい本体のライセンス・公開ゲートは従来のまま。
- APIの公開済み prerelease vX.Y.Z-preview の最大数値版（5.0.10以上）を選ぶ。Setup専用タグ・Draftを対象外。GitHubの固定URL、HTTPSホストallowlist、同一配布元のdigest・チェックサム・サイズ、既存アップデーター互換ZIPレイアウト、試験起動を検証。発行元署名ではない。
- 新規導入専用。%LOCALAPPDATA%\Programs\PDF Works を固定入口とし、本体の既存updaterが %LOCALAPPDATA%\PDF Works\versions へ更新する。設定、PDF、managed版、既存導入先には触れない。既存配置がある場合はアプリ内更新を案内。既存のインストールに対する再導入・任意配置・アンインストール登録は未実装で、正式採用前の課題。ショートカットは既存を上書きしない。
- 最新確認後に版とサイズ、未署名であることを提示。ダウンロードと展開はワーカー。キャンセルは通信/展開中に確認し、試験起動中は終了まで待つ。試験起動を強制終了しない。中断で残る可能性のある一意のstageは既存アプリと区別。プロキシ必須環境は未対応。
- CIでコンパイル、選択/URL/ZIP拒否、公開Releaseから認証なし取得、実EXE試験起動、リンク、再実行時の占有拒否、データ保全を試す。未署名、実機未確認。App Factory共通kit正式版の導入ではなく、個別の評価実装。PR #22のオフラインSetupとは別であり、旧安全性チェックの拒否を迂回しない。公開は検証と配布条件確認後。

## 1.0.0 公開候補
PR #24の747bb535で [CI](https://github.com/moyashimisosoup/pdf-works/actions/runs/48211046719) 成功。Setup 29,696 bytes、公開Releaseの認証なし取得、チェックサム、展開、試験起動、リンク、占有拒否・利用者データ保全を実測。最終候補ではファイルバージョンと試験起動タイムアウト時のstage保持を追加し再試験。Setup本体はOS提供の.NET Frameworkを使用し追加ランタイムを配布しない。Appの配布ゲートには触れない。
公開は main の専用承認マーカーを追加したpushだけで、Setupの再ビルド・実公開ZIPによるインストール試験・SHA256・厳密なソース参照・AGPLライセンスの同梱を確認して別タグ setup-online-v1.0.0 へ行う。同タグ上書きなし。Setupはプレビュー版のみ対象。ユーザー実機のGUI・再導入・アンインストール登録・配布元署名は未完了。
