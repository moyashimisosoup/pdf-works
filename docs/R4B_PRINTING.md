# R4B 印刷基盤（実装途中）
- R4A v5.0.9-preview / main 6d8a9467 を基点とする独立ブランチ。Smart Align PR #19 には干渉しない。
- 印刷の物理寸法は PDF point、プリンターの印刷可能領域に対して中央配置。fit は拡大縮小、actual は収まらなければ拒否。
- 既存 session_source/save_edited_pdf を利用して編集後の順序・回転・傾き・加工を反映。元ファイルを変更しない。
- プレビュー96 dpi / 印刷300 dpi の同じ配置計算、各ページを個別にワーカー描画。500ページ、30M画素/ページ、500M画素/ジョブ上限。
- 次: QtPrintSupport を使うダイアログ、全対象検証後の明示確認、プレビュー送り、キャンセル、印刷スプール。Qtのドライバー処理がGUIを占有する可能性の評価、仮想PDF出力での回帰試験。自動向き・ベクター印刷は未採用。
- Qt公式: https://doc.qt.io/qtforpython-6/PySide6/QtPrintSupport/QPrinter.html
- 現時点は基盤と単体試験のみ。UI、EXE、実プリンター、公開は未完了。
