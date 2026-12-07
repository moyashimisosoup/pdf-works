# APP-005 R3A トリミング・用紙・配置

- 2026-12-08、v5.0.5-previewから継続。AGENTS.mdとWORKSPACE_REDESIGN.mdを確認。開発branch feature/app005-r3-page-geometry、[PR #15](https://github.com/moyashimisosoup/pdf-works/pull/15)、HEAD f2a5dd1f42a37c6f0b90830213b1ac98628987fa。
- 全ページ／選択ページへのmm単位トリム、A3/A4/A5/JIS B4/B5/任意寸法、縦横、四辺共通余白、fit/幅/原寸/倍率、XY移動を実装。別ダイアログで先頭対象ページを実際の出力処理でプレビューし、変更後は再確認必須。はみ出しは明示許可、保存は全対象ページを検証。spawn workerでベクター加工、R2複数原本を利用し別名出力。既存編集セッションは変えない。500ページ上限。ローカル一時PDFは通常処理終了時に削除。Cropは秘匿・墨消しではない。しおり/注釈/リンク/署名/フォーム/添付/暗号化等を含む原本は拒否。文書単位メタデータは再構築時保持しない。
- [Backend #47946521517](https://github.com/moyashimisosoup/pdf-works/actions/runs/47946521517) 成功。[Windows UI #47946521313](https://github.com/moyashimisosoup/pdf-works/actions/runs/47946521313) の新規R3出力・ダイアログ試験成功、全ジョブ終了未確認。[EXE #47946521329](https://github.com/moyashimisosoup/pdf-works/actions/runs/47946521329) 実行中。新ダイアログ実画面目視と利用者PC受入未確認。
- R3Aは加工した別名PDFを出力する方式。ページインスタンス単位の変形・Undo/Redoへの統合、ドラッグで範囲指定、混在ROI、A/B拡張は後続。R2の直接ドラッグも残る。work_id未照合。公開はCI合格後の別工程。

## 統合・公開準備
- f2a5dd1の3CI全成功を照合。PR #15 main統合41b8eaf99eed23ec78629862c3d2fd580a4d425b。v5.0.6-preview版番号と公開ゲートa9a6ab7c364f54cdd9fb7dc75b92b891c848e024をmainへ保存。[公開CI #47946987042](https://github.com/moyashimisosoup/pdf-works/actions/runs/47946987042)開始確認。旧版保全、新版公開と実機受入は未確認。

## R3A公開完了（2026-12-08 08:45:42 JST）
- [v5.0.6-preview](https://github.com/moyashimisosoup/pdf-works/releases/tag/v5.0.6-preview) draft=false、タグ a9a6ab7c364f54cdd9fb7dc75b92b891c848e024。公開CI #47946987042 prepare/publish成功、173試験合格・警告1件、ZIP 67,669,854 bytes・SHA256 fde99428ac121669a27da27700f7106617b4bbc153125de33f4127b5dcb2b768 が公開asset digest一致、4配布物確認。利用者PC受入未確認。R3Bへ進む。
