# APP-005 R3C 加工・編集履歴統合

- 2026-12-08 JST。R3B v5.0.7-preview公開・174試験・配布ZIP SHA256一致を確認。AGENTS.mdとWORKSPACE_REDESIGN.mdに従いR3Cへ着手。
- PR #17、branch feature/app005-r3c-session-geometry、最新HEAD 81f47f6ebeab419a8c9f50b68007897d8bfbea9b。PageSpecの不変加工設定、全/選択ページへの反映・解除、既存設定再編集、Undo/Redo、複製/切貼継承、未保存判定、通常表示/サムネイル/別名保存/抽出/分割に接続。適用前に全対象の寸法と原本の構造をワーカー検証。加工済みページは回転・傾き変更前に加工解除が必要。ROI/最適化は保存し開き直す。従来の傾き付き抽出/分割制限も維持。独立した対象のみ別名出力も残す。加工は墨消しではない。
- Backend #47954955615、Windows UI #47954955531 成功。R3専用試験8件成功（描画RGB一致・保存寸法・別サイズ2枚目の不正設定拒否・抽出/分割・原本バイト不変）。EXE #47954955611 実行中の時点で記録。新ダイアログの目視、利用者実機・DPI・性能は未確認。ワーカーの加工ページ再描画では1ページの一時PDFを生成するためキャッシュと速度計測は後続。四隅ハンドル・ページ直接ドラッグ・混在ROIも残る。R4未着手。work_id未照合。

## 統合・公開準備
- 最新HEAD 81f47f6ebeab419a8c9f50b68007897d8bfbea9b のBackend #47954955615・Windows UI #47954955531・EXE #47954955611 は全てcompleted/success。PR #17 main統合71152f9d2f898722b6575539125365d6f915a710。v5.0.8-preview版番号・公開ゲート da900d6bab15d10e325681c61567eb2548450c2d 保存、[公開CI #47955351016](https://github.com/moyashimisosoup/pdf-works/actions/runs/47955351016)開始確認。Release未照合、実機受入未確認。

## R3C公開完了（2026-12-08 09:39:44 JST）
- [v5.0.8-preview](https://github.com/moyashimisosoup/pdf-works/releases/tag/v5.0.8-preview) draft=false。公開CI #47955351016 prepare/publish成功、177試験合格・警告1件。ZIP 67,684,029 bytes、SHA256 44cb39040242498e786e6486b09e822be4d440b135a2d33ad577bab3f6c5ca6d は公開asset digestとCIログ一致。4配布物確認。実機未受入。R4Aへ着手。
