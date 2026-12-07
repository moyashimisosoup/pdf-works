# APP-005｜初回EXE公開・共通アイコン完成｜2026-12-07 JST

- 正本: moyashimisosoup/pdf-works, main。
- PR #7: EXE内更新機構をmain統合。PR #8: ドロップ・右クリック編集・AGPL-3.0-only・圧縮B案。PR #9: 軽量依存構成・公開工程・16種共通アイコンをmain統合（merge de04e37ee7869a83a7cb9d89babd48c6aa0b9254、tested PR head 11c620c7e9909383cc0de772e2e2651d710179e4）。
- 初回公開承認マーカーを追加した配布コミット: 8882fb994fb8ecd45037e716148a2d432ed1407b。
- [公開Release v5.0.1-preview](https://github.com/moyashimisosoup/pdf-works/releases/tag/v5.0.1-preview): 非Draft、prerelease、公開日時 2026-12-07 12:38:11 JST（GitHub API published_at）。
- [公開CI #47743442093](https://github.com/moyashimisosoup/pdf-works/actions/runs/47743442093): prepare/publishとも成功。Windows 153 passed, 1 warning。配布ZIP展開・試験起動成功。
- 配布ZIP: 65,373,600 bytes、SHA-256 e1aff2e3085e07cfdc7e8f3b2b943049c109dd817c2823a871d0b4af950c4905。CI算出値とGitHub asset digestが一致。
- 4点をReleaseで読戻し: pdf-works-windows-x64-preview.zip、SHA256SUMS.txt、corresponding-source.json、SOURCE-AND-LICENSES.txt。依存の告知を同梱し、上流ソースの版・取得先・ハッシュを収集。法的な適合性の保証ではない。
- アイコン16種は ui/workspace_icons.py に登録、傾き・Undo・更新を識別しやすくし、圧縮B案を維持。通常ボタン、ページ右クリック、A/B画面に適用。描画試験で16種の非空・相互相違を確認。
- 初回公開は特定版専用の承認マーカーpushからCIを起動。以後は版を増やして main の workflow_dispatch（publish=true）を明示的に実行する。通常pushは公開しない。

## 未確認・次の1操作
実際のユーザーWindows PCでEXEを起動し、人工PDFで基本操作を確認する。実際の版間ネットワーク更新は次の版の公開後に確認（現在の公開版は初回のみ）。更新確認はアプリ内から手動、取得・検証・切替は自動。無人自動更新/署名なし警告回避は対象外。不要な管理版は正常終了後に既定1版を保持し整理する仕様。実機での版整理は未確認。既存のPDF・設定は管理版整理から除外。学校資料をGitHubへアップロードしない。
