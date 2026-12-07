# APP-005｜Workspace Redesign R1A｜2026-12-08 JST
- 起点main: ed26ea06f8ace0d2e870dc0af88748b339635555。公開v5.0.1-preview保全。
- P0 [PR #10](https://github.com/moyashimisosoup/pdf-works/pull/10) HEAD f73ccfdbe1f84706d536368644646ba5fc68a034。CI #47899699520 は queued、Windows UI/EXE結果未確認、未統合。
- R1A [PR #11](https://github.com/moyashimisosoup/pdf-works/pull/11) branch feature/app005-workspace-r1-shell-20261208 HEAD 486871b135c0b7fdb2c92d56c73bc8a9dcf89e12。P0と独立したmain起点。PR作成時刻2026-12-08 04:25:55 JST（GitHub）。PR #11 CI結果未取得。
- 実装: WorkspaceShell共通QAction、7分類メニュー、QToolBar、右側の開閉可能な調整パネル、既存ボタンの編集処理と有効状態を再利用、更新はヘルプ、Ctrl+Sは非上書き別名保存、F11/ESC。ページ一覧は同一QListWidgetをIconModeへ切替、小中大、現在ページ/選択維持、ダブルクリック復帰、可視セル＋1行の遅延サムネイル。テストとスクリーンショットスクリプトを追加/更新。
- [R1A仕様](https://github.com/moyashimisosoup/pdf-works/blob/feature/app005-workspace-r1-shell-20261208/docs/WORKSPACE_R1_SHELL.md)。主な制約: 大サムネイルも既存104px画像を再利用、狭幅/DPI・実際の画面操作は未検証。既存の右クリック単独ページ操作を維持。新規結合/挿入/ドラッグ並べ替え/複製/Redo等はR2。全体UIの完成見本・R1B・R2以降は未完。
- 両PRはmain未統合、公開EXE未更新。実機試験/版間更新未確認。次の1操作: PR #10/#11の最新HEADとCIの照合、必要な修正後P0とR1Aを順に統合して競合・回帰を確認。正本mainの変更は設計進捗記録のみ。学校資料を送信しない。
- work_idは未照合。正式なHANDOFF_READYが必要ならSession Deckの登録を確認し、最新HEAD/PR/CIを引継ぐ。
