# APP-005｜Workspace Redesign / P0精密操作開始｜2026-12-08 JST
- ユーザー承認範囲: 前回詳細設計の文書化、実装開始。矢印による微調整・表示移動、Ctrl+ホイール、連続ズーム、ウィンドウ拡大を優先。
- 起点 main: ec53a8af2527e07824a25a5998c1d5391a8e3106。公開済み v5.0.1-preview は変更していない。
- [PR #10](https://github.com/moyashimisosoup/pdf-works/pull/10), branch feature/app005-precision-workspace-20261208, HEAD f73ccfdbe1f84706d536368644646ba5fc68a034。設計文書 docs/WORKSPACE_REDESIGN.md と既存4文書に追記。P0ソース・人工Qt操作試験を保存済み。main未統合・公開EXE未更新。
- P0: 通常ビューCtrl+ホイール50–300%、矢印40px/Ctrl10px表示移動。重ね画面50–600%連続拡大、矢印0.1mm/Shift1mm/Ctrl0.01mmでAだけ移動。左ドラッグ累積差分、中ボタン・Space+左ドラッグは表示移動。最大化/F11、Esc復帰。180%以上で1回だけ高精細描画要求、同一シーン座標と出力数値を維持。出力コアの物理変形は変更しない。
- 確認: PR作成・ソース保存。2026-12-08 04:13:59 JST GitHub Actionsにて[Backend CI #47899699520](https://github.com/moyashimisosoup/pdf-works/actions/runs/47899699520) queued。新CI結果・Windows実機・高DPI/マウス操作感・版間更新は未確認。
- 次の1操作: PR #10の最新HEADについてWindows Qt・バックエンド・EXE試験結果を照合し、失敗があれば修正。P0安定化の後、R0主要4画面完成見本とR1共通UIに進む。R2〜R5未実装。
- 学校のPDFを外部送信しない。実機受入とCIを分ける。
