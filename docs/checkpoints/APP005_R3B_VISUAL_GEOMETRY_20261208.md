# APP-005 R3B 視覚加工

- 2026-12-08 JST。R3A v5.0.6-preview公開を照合（08:45:42、173試験、ZIP SHA256一致）。
- PR #16、branch feature/app005-r3b-visual-geometry、HEAD a23991f3f7c66f95d7cc59e965bf710b2006cdbe。加工ダイアログの元紙面・加工後タブ、残す矩形のマウスドラッグ、範囲外シェード、mm入力同期、加工後のドラッグ移動・確定時再プレビュー、範囲解除/中央戻しを実装。プレビューは先頭対象ページ。配置ドラッグ中は近似表示、確定時はPDFワーカーが正確に再描画。数値変更時は保存を再プレビューまで禁止。別名出力・元PDF非上書き維持。
- Backend #47948245308、Windows UI #47948245299 成功、新規マウス操作とワーカー試験成功。EXE #47948245239 実行中の時点で記録。新ダイアログの実画像目視・利用者実機・四隅ハンドル・履歴統合は未確認/未実装。R3C以降未着手。work_id未照合。次は最新CI照合・main統合・公開。

## 統合・公開準備
- HEAD a23991f3f7c66f95d7cc59e965bf710b2006cdbe のBackend #47948245308・Windows UI #47948245299・EXE #47948245239 は全てcompleted/success。PR #16 main統合689ceb9b4c017c3ff3f58cf44018faec23d0f2c9。v5.0.7-preview版番号・公開ゲート f0927144ecfe5ccd7f0e4ff2b76035313de53404 保存、[公開CI #47948633795](https://github.com/moyashimisosoup/pdf-works/actions/runs/47948633795)開始確認。Release未照合、実機受入未確認。四隅のリサイズハンドル・履歴統合は後続。
