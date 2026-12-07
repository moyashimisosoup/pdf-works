# APP-005 R1B｜UIブラッシュアップ実装開始（2026-12-08 JST）
- 起点 main 5c846585e0a68907c59569a5b07d1d686f159f87。公開 v5.0.2-preview を維持。
- [PR #12](https://github.com/moyashimisosoup/pdf-works/pull/12), branch feature/app005-r1b-soft-outline-20261208, HEAD b063edde437dae16dcabf5f762adabb5c60bd7f6（GitHub commit 05:30:43 JST）。
- ユーザー実画面レビュー・書体/コンパクト配置要望を反映。UI_DESIGN.mdに新規則を追記。OS標準サンセリフRegular（Windows Segoe UI/Yu Gothic UI/Meiryo）、旧フォント設定欄を非表示、平坦なボタン、左右回転/Undo/更新再描画（圧縮B維持）、Bento調整パネル、下部ページ送り/ズーム、左欄開閉、空画面、実コンボポップアップの丸角クリップ、対応Windowsのネイティブタイトルバー色、A/B共通外観を実装。ChatGPTの書体完全一致は保証しない。
- テスト追加/更新、CI [UI](https://github.com/moyashimisosoup/pdf-works/actions/runs/47912251895) / [EXE](https://github.com/moyashimisosoup/pdf-works/actions/runs/47912252181) / [Backend](https://github.com/moyashimisosoup/pdf-works/actions/runs/47912251803) 実行開始確認。結果未確認。main未統合、公開未更新。
- 未完: Windows実画面の角/影/DPI/高密度配置の評価、カード折畳み、倍率スライダー、専用アプリアイコン、右クリック等全ポップアップの外枠処理、全ダイアログ外観。R2以降未着手。次の1操作はPR #12 CI確認・画面検証、必要修正。公開版は検証後に版番号を更新。work_id未照合。PDF処理や更新のコア変更なし、学校資料は外部送信しない。

## 追記：3CI成功（2026-12-08 05:39 JST照合）
- PR #12 HEAD b063edde437dae16dcabf5f762adabb5c60bd7f6 のBackend #47912251803、Windows Qt UI #47912251895、Windows EXE #47912252181 はすべて completed/success。PRはopen/mergeable、main未統合。照合時main ada8d916338f37829620caf5d453b13dcba46c64。公開版 v5.0.2-preview を維持。
- 次工程はCIスクリーンショット/実機の視覚確認と残項目の必要性判断、候補版の版番号・公開ゲート整備、統合・配布CI・Release照合。カード折畳み/倍率スライダー/専用アプリアイコン等は未完。R2以降未着手。work_id未照合。

## 追記：CI画像の文字欠落・公開前修正（2026-12-08）
- 旧HEAD b063eddeのWindows CI画像artifact 16100078003（SHA256照合済み）7枚を取得し、通常画面・プルダウンを目視。日本語等の文字が四角形となる重大な描画問題を確認。CI成功と画像受入を区別。利用者PCでの発生は未確認。
- [修正HEAD 85df0026](https://github.com/moyashimisosoup/pdf-works/commit/85df00263b9080db47f4d1faa0506fa50f4a2c5c) をPR #12に反映・読戻し済。OS標準優先、Qt glyph probe、必要時のみ既存のピン留めOFL Regularを登録・使用、ビルド時取得/同梱・告知・キャプチャの欠落検出、5.0.3b1/v5.0.3-preview版番号更新。PDF処理コア不変。新しい画像や実EXEでの修正効果は未確認。
- 新HEADの [UI #47921168383](https://github.com/moyashimisosoup/pdf-works/actions/runs/47921168383)、[Release prepare #47921168415](https://github.com/moyashimisosoup/pdf-works/actions/runs/47921168415)、[Backend #47921168465](https://github.com/moyashimisosoup/pdf-works/actions/runs/47921168465)、[EXE #47921168348](https://github.com/moyashimisosoup/pdf-works/actions/runs/47921168348) は開始/待機確認のみ。main未統合・v5.0.2-preview保全。公開ゲートは旧版固定のまま、新版の公開は未実施。次は最新CIと新画像確認、修正効果確認後に公開手順へ進む。work_id未照合。

## 追記：再キャプチャの受入不合格・ネイティブ描画検証へ
- 85df0026の4CIは全てcompleted/success。ただし再取得したartifact 16105751191（SHA256照合済み）の通常画面は依然として文字が四角形。shaping probeのみでは受入不可。
- [最新HEAD fed4c320](https://github.com/moyashimisosoup/pdf-works/commit/fed4c32029fd98344de01ea374824e896c6b1a7a) をPR #12へ保存・HEAD読戻し確認。画面キャプチャをWindows native QPAに変更、実QLabelの異なる日英字の描画画像を比較して欠落を検出、フォント候補は明示的なQFontから生成。利用者PCでの文字欠落は未確認、最新CIはまだ未取得。main統合・公開保留。次は最新CI結果と新画像の目視確認。

## 追記：R1Bネイティブ描画受入・main統合・公開開始（2026-12-08 JST）
- HEAD fed4c32029fd98344de01ea374824e896c6b1a7a のBackend #47921849590、UI #47921849577、EXE #47921849635、Release prepare #47921849670 は全てcompleted/success。prepare実測159 passed、1 warning、展開起動・ハッシュ検証成功。
- UI artifact 16105661362 のZIP SHA256 5cd20b1a5ed771e1b6f4cd6dbd068c3e5591239d1353d5ff6fcad1e3929f9331 を照合し、通常・プルダウン・空状態・切り出し一覧の文字表示を目視確認。欠落四角形はネイティブQtキャプチャで解消。利用者PC・DPI別・ネイティブタイトルバーは未確認。
- ユーザーの完遂指示に基づき [PR #12](https://github.com/moyashimisosoup/pdf-works/pull/12) をmainに統合（bf61b8255e8f58760bd5e20207b932ebb053c7f8）。旧公開2版は保持。公開ゲートをv5.0.3-preview専用に更新し、承認マーカーと同時にmainへ反映（4512ae27078bb83379e30503b7e82de549ff2be6）。[公開CI #47922800004](https://github.com/moyashimisosoup/pdf-works/actions/runs/47922800004) 開始確認。新版Releaseの存在・配布物はまだ未照合。カード折畳み・倍率スライダー・専用アイコンは後続、R2以降未着手。work_id未照合。

## R1B公開完了 CHECKPOINT（2026-12-08 06:28:42 JST公開）
- [v5.0.3-preview](https://github.com/moyashimisosoup/pdf-works/releases/tag/v5.0.3-preview) を公開済み（draft=false、prerelease=true）。[公開CI #47922800004](https://github.com/moyashimisosoup/pdf-works/actions/runs/47922800004) prepare/publishともcompleted/success。159 passed、1 FutureWarning（fitz importの将来廃止）。
- タグのcommit 4512ae27078bb83379e30503b7e82de549ff2be6 とビルド記録一致。配布ZIP 67,637,876 bytes、SHA256 372c100a530bc6ec4a8454655925733e5a5b7802a4ad3f9dda3edac3056a6cbb はCI展開起動検証ログとRelease asset digest一致。配布4点（ZIP、SHA256SUMS.txt、corresponding-source.json、SOURCE-AND-LICENSES.txt）公開確認。v5.0.1/v5.0.2-preview保持。
- R1B公開工程完了。利用者PCでの起動・v5.0.2→v5.0.3更新、DPI/ネイティブタイトルバー等は未受入。カード折畳み・倍率スライダー・専用アイコンは後続。R2未着手、次の開発は複数PDF/結合/複製/Redo基盤。work_id未照合。
