# APP-005 更新確認フリーズ対策

- 2026-12-08 利用者から「最新版を確認しています…」で操作不能の報告。画面のみでは個別通信障害の原因は確定不能。旧実装には新版なし分岐があるが、通信が戻るまで×/Escを無効化、全体期限なし、QThread待ちあり。
- [PR #13](https://github.com/moyashimisosoup/pdf-works/pull/13) / HEAD a48a761e72a51e98887c5394fe778baa3af2559e を保存・読戻し確認。確認専用処理をQtから独立した読み取り専用通信へ分離、キャンセル/×/Esc、20秒UI期限、遅延結果の無視、放棄通信最大2件。ダウンロード・検証・切替は従来仕様で別工程。v5.0.4-preview候補。
- 回帰試験4件（新版なし・通信エラー・期限・キャンセル）追加。CI [Backend](https://github.com/moyashimisosoup/pdf-works/actions/runs/47927519810)、[UI](https://github.com/moyashimisosoup/pdf-works/actions/runs/47927519626)、[EXE](https://github.com/moyashimisosoup/pdf-works/actions/runs/47927519479) 開始確認のみ。main未統合、v5.0.3維持。実機修正効果未確認。
- R2 branch feature/app005-r2-page-foundation は作成済みだがコミットなし（main起点 f494f259）。今回の不具合対応を優先。次は最新CI確認→公開ゲート→配布確認→実機受入。work_id未照合。
