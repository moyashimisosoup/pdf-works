# APP-005｜v5.0.2-preview 統合候補｜2026-12-08 JST
- 公開版は v5.0.1-preview のまま。main は作業前 3f7b5eda6be8f7828716f11717ef79ee2723e605（CHECKPOINT）。ユーザーは実装反映まで進めるよう指示。
- P0 PR #10 と R1A PR #11 の変更ファイルを照合、重複なし。PR #11 のbaseをP0開発ブランチへ変更し、同ブランチにmerge 8ffe7738f5742c5ee8835b30e4ac3be1ccf34747。mainへのマージではない。
- 統合候補: [PR #10](https://github.com/moyashimisosoup/pdf-works/pull/10)、branch feature/app005-precision-workspace-20261208、HEAD a14cddd035422798b54b28e196c2ff765b0c7335（2026-12-08 04:47:45 JST、GitHub commit時刻）。v5.0.2-preview / package 5.0.2b1 を一致させ、更新試験の旧版/新版を固定。
- v5.0.2-preview 専用の release/approved-v5.0.2-preview.txt と公開ワークフローを候補に保存。mainへ入った場合のみpushで配布開始。Windows全試験・対応ソースと告知・実ZIP展開起動・digest・4配布物確認を通過した場合だけ公開。既存Releaseを上書きしない。
- CI阻害: [旧P0 CI #47899699520](https://github.com/moyashimisosoup/pdf-works/actions/runs/47899699520) queued、ジョブなし。統合候補HEADのCI取得結果なし。mainは必須チェックなし（branches/main API）。無検証auto-mergeは使わない。原因は未特定。統合候補の動作・main統合・EXE公開・実版間更新は未確認。
- 次の1操作: PR #10 HEAD a14cddd のWindows/Backend/EXE/Release CI照合。失敗修正後にmainへmergeし、承認マーカーで開始する配布CIと公開Releaseの実在/asset digestを確認。次期UIの実機評価はその後。R1B/R2以降は未実装。work_id未照合。
