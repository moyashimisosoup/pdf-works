# APP-005｜v5.0.2-preview 統合候補｜2026-12-08 JST
- 公開版は v5.0.1-preview のまま。main は作業前 3f7b5eda6be8f7828716f11717ef79ee2723e605（CHECKPOINT）。ユーザーは実装反映まで進めるよう指示。
- P0 PR #10 と R1A PR #11 の変更ファイルを照合、重複なし。PR #11 のbaseをP0開発ブランチへ変更し、同ブランチにmerge 8ffe7738f5742c5ee8835b30e4ac3be1ccf34747。mainへのマージではない。
- 統合候補: [PR #10](https://github.com/moyashimisosoup/pdf-works/pull/10)、branch feature/app005-precision-workspace-20261208、HEAD a14cddd035422798b54b28e196c2ff765b0c7335（2026-12-08 04:47:45 JST、GitHub commit時刻）。v5.0.2-preview / package 5.0.2b1 を一致させ、更新試験の旧版/新版を固定。
- v5.0.2-preview 専用の release/approved-v5.0.2-preview.txt と公開ワークフローを候補に保存。mainへ入った場合のみpushで配布開始。Windows全試験・対応ソースと告知・実ZIP展開起動・digest・4配布物確認を通過した場合だけ公開。既存Releaseを上書きしない。
- CI阻害: [旧P0 CI #47899699520](https://github.com/moyashimisosoup/pdf-works/actions/runs/47899699520) queued、ジョブなし。統合候補HEADのCI取得結果なし。mainは必須チェックなし（branches/main API）。無検証auto-mergeは使わない。原因は未特定。統合候補の動作・main統合・EXE公開・実版間更新は未確認。
- 次の1操作: PR #10 HEAD a14cddd のWindows/Backend/EXE/Release CI照合。失敗修正後にmainへmergeし、承認マーカーで開始する配布CIと公開Releaseの実在/asset digestを確認。次期UIの実機評価はその後。R1B/R2以降は未実装。work_id未照合。

## 追記：統合候補のCI再開・UI修正
- 旧統合HEAD a14cddd: [Backend](https://github.com/moyashimisosoup/pdf-works/actions/runs/47904448527) 成功、[EXE](https://github.com/moyashimisosoup/pdf-works/actions/runs/47904448550) 成功、[Release prepare](https://github.com/moyashimisosoup/pdf-works/actions/runs/47904448580) 成功（157 passed, 1 warning、ZIP 65,393,954 bytes、展開・起動成功）。[Windows UI](https://github.com/moyashimisosoup/pdf-works/actions/runs/47904448535) は操作試験通過後のcapture_ui.pyで押下時ピクセル変化なしにより失敗。終了時に破棄済みQListWidgetを参照するeventFilter例外もログで確認。
- 修正コミット 59b9944: QToolButton:pressedの明示スタイル、eventFilterが破棄済み一覧のviewport()を取得しないよう修正。f9265862: capture_ui.pyは可視・有効なボタンと実際の可視紙面内のROIを操作。試験基準を緩めていない。
- 最新HEAD f9265862ea05bed0e8acb325eba4fa46919d577f（GitHub commit UTC 2026-12-07T19:54:02Z）。再検証結果未取得。PR #10未統合・公開版v5.0.1-preview維持。次の1操作は修正HEADのCI照合、合格後にmainへ統合し公開CIを確認。旧HEADの成功は最新HEADの合格とは区別する。

## 追記：最終候補合格・main統合
- 最新修正HEAD f9265862ea05bed0e8acb325eba4fa46919d577f の [Backend](https://github.com/moyashimisosoup/pdf-works/actions/runs/47905448216)、[Windows UI](https://github.com/moyashimisosoup/pdf-works/actions/runs/47905448204)、[EXE](https://github.com/moyashimisosoup/pdf-works/actions/runs/47905448087)、[Release prepare](https://github.com/moyashimisosoup/pdf-works/actions/runs/47905448085) がすべて成功。157 passed, 1 warning、配布候補ZIP 65,394,546 bytes、展開起動成功。UI押下キャプチャと終了時参照エラー修正を確認。
- PR #10 をmainへmerge b3222a03839561d7e2dc9310e9c4f650b39bcd2d（2026-12-08 05:00:16 JST、GitHub commit）。[公開ワークフロー #47906241354](https://github.com/moyashimisosoup/pdf-works/actions/runs/47906241354) 起動。公開完了はRelease APIで別途確認する。
- v5.0.1とv5.0.2のupdater.pyはCURRENT以外同一。更新メニュー移設をREADME/UPDATE.mdへ反映。実配布版間の切替は利用者PCで未確認。
