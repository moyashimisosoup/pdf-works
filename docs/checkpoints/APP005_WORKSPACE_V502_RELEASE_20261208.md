# APP-005｜P0・R1A v5.0.2-preview公開｜2026-12-08 JST
- 正本: moyashimisosoup/pdf-works / main。配布commit b3222a03839561d7e2dc9310e9c4f650b39bcd2d、PR #10 merged（PR #11を候補内へ統合済）。
- 最新候補HEAD f9265862ea05bed0e8acb325eba4fa46919d577f の4CI成功。main公開CI [#47906241354](https://github.com/moyashimisosoup/pdf-works/actions/runs/47906241354) prepare/publish成功。Windows 157 passed, 1 warning、ZIP展開・試験起動成功。終了時QListWidget参照エラーは修正後ログに現れず。
- [v5.0.2-preview](https://github.com/moyashimisosoup/pdf-works/releases/tag/v5.0.2-preview) 公開済（非Draft、prerelease）。GitHub published_at 2026-12-07T20:02:57Z = 2026-12-08 05:02:57 JST。ZIP 65,394,067 bytes、SHA-256 d07f9b767ed17a75d2e38c445f765df0a8af2ae389f1cbffbee1a3b313c6414e がCIとGitHub asset digestで一致。ZIP、SHA256SUMS.txt、corresponding-source.json、SOURCE-AND-LICENSES.txt の4点確認。旧版Releaseを保全。
- P0: Ctrl+wheel連続表示ズーム、Aだけ矢印0.1mm/Shift1mm/Ctrl0.01mm、ドラッグ、独立パン、F11、拡大時2段階高精細描画。R1A: 7メニュー、共通QAction、ツールバー、開閉調整パネル、同一モデルのページ一覧3サイズ。更新はヘルプへ移設。既存の非上書き、PDFワーカー、AGPL、旧版整理を保全。
- v5.0.1とv5.0.2のupdater.pyはCURRENT以外一致。公開配布経路成立。実際の利用者PCでのネットワーク更新・新版起動・旧版保持、DPI・視認性・精密操作の受入は未確認。v5.0.1のアップデートから更新を確認し、人工PDFで動作を確認する。
- 今回の公開工程は完遂。全体再設計計画のR1B（細部のUI・狭幅/高DPI・左パネル・コンテキスト規則等）、R2（複数原本、挿入・複製・移動・Redo等）、R3〜R5は未完。次工程では実機受入結果を反映する。work_id未照合。学校資料は外部送信しない。
