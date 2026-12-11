# pdf-works

**Lightweight PDF workbench for Windows**  
軽量・高速・シンプルなPDF編集と、全ページ共通領域の切り出し・一覧化を目指すWindowsデスクトップアプリ。

> **状態（2026-12-07）**：Windows用Qt PDF編集beta。ページ編集、傾き微調整、A/B縮尺合わせ、範囲切り出し、抽出・分割、容量最適化、アプリ内更新に対応。初回Windows EXEプレビューの配布状況は[Releases](https://github.com/moyashimisosoup/pdf-works/releases)を参照。利用者PCでの全機能受入・実配布版間の更新確認は未完了。

**v5.0.11-preview（起動アイコン統合候補）**：印刷・共通書き出し、画質補正、ページ番号・文字透かし。公開状況はReleasesを参照。実プリンター・利用者PCでの受入は別工程です。画質補正は対象ページを画像化します。

## 開発の原則

1. **操作の応答性を最優先**：UIをPDF描画・保存・OCRから分離し、フリーズを許容しない。
2. **必要な部分だけ処理**：ページ全体や40ページ全件を起動時に高解像度化しない。
3. **共通領域切り出しを基本機能に**：1ページ上の範囲指定を全ページの同じ相対位置へ適用し、タイル一覧・拡大・出力が可能。
4. **元PDFを保護**：編集操作は非破壊で管理し、初期動作は「名前を付けて保存」。無断上書きはしない。
5. **UIはSoft Outline**：単一オフホワイト背景、ふっくらした角丸の輪郭、単色線画アイコン、丸ゴシック系日本語フォント。
6. **OCRは遅延導入**：まず閲覧・ページ編集・共通領域切り出しを安定化してから追加。

## v5で実現する機能

| 順序 | 機能 | 位置付け |
| --- | --- | --- |
| v5.0-alpha | 独立Qtウィンドウ、PDF表示、50〜300%拡大、スクロール | 安定性基盤 |
| v5.0-beta | 回転・削除・並べ替え・取り消し・別名保存 | ページ編集 |
| v5.0 | 共通領域指定、全ページ切り出し、別ウィンドウ一覧、拡大照合、PDF/PNG出力 | 中核 |
| v5.1 | 文字濃度・明るさ・コントラスト補正 | 後続 |
| v5.2 | 手書き番号OCR・訂正・番号順整列 | 後続 |
| v5.3 | 確認済み訂正サンプルの蓄積・モデル評価 | 後続 |

## 技術構成（採用済みと今後の計画）

- UI：**PySide6 / Qt Widgets**（pywebview・ブラウザ内蔵を使わない）
- PDF：**PyMuPDF**（AGPL-3.0、配布版はPyMuPDF Lite）
- 描画処理：GUIとは分離したワーカープロセス。PDF文書オブジェクトはプロセス間で共有しない。
- 画像表示：表示中のページと画面内のタイルだけ描画し、キャッシュ容量を制限。
- OCR：標準アプリから切り離したオプション機能（未実装）。
- 配布：Pythonの事前インストール不要なWindows x64 EXE（onedir形式）。

## ドキュメント

- [製品仕様](docs/SPEC_V5.md)
- [技術構成](docs/ARCHITECTURE.md)
- [UIデザイン](docs/UI_DESIGN.md)
- [性能・フリーズ対策](docs/PERFORMANCE.md)
- [開発計画](docs/ROADMAP.md)
- [ワークスペース再設計](docs/WORKSPACE_REDESIGN.md)
- [試験計画](docs/TEST_PLAN.md)
- [設計決定と未決事項](docs/DECISIONS.md)
- [旧v4系との関係](docs/MIGRATION_V4.md)
- [ライセンス・配布方針](docs/LICENSING.md)

## ディレクトリ

```text
src/pdf_works/       実装済みアプリ本体
  ui/               Qt Widgetsの画面とモデル
  core/             PDF編集の非破壊モデル・処理
  workers/          描画・出力のワーカープロセス
  resources/icons/  アイコン等（第三者画像は権利確認後）
tests/               自動試験（個人情報を含まない人工PDFを利用）
docs/                正本の仕様と記録
.github/             CI等を必要に応じて設置
```

## 開発・個人情報に関する注意

実際の学校資料、個人情報を含むPDF、手書き数字の生サンプル、個人の出力ファイルはこの公開リポジトリにコミットしないでください。評価データは別の非公開保存先で管理し、公開テストには人工データを使用します。

## Windows EXEで起動する

[Releases](https://github.com/moyashimisosoup/pdf-works/releases) に公開版がある場合は、`pdf-works-windows-x64-preview.zip` を取得し、新しいフォルダへ展開して `PDFWorks.exe` を起動してください。`_internal` はEXEと同じフォルダに保持します。Pythonの導入は不要です。以降はアプリ内から新版を確認します（v5.0.1は「アップデート」、v5.0.2以降は「ヘルプ」→「更新を確認」）。未署名のプレビュー版のためWindowsの警告が出る場合があります。

## 開発用ソース版で起動する（Python 3.11+）

最も簡単な方法は、リポジトリの `main` ブランチを[ZIPで取得](https://github.com/moyashimisosoup/pdf-works/archive/refs/heads/main.zip)して展開し、**`start-pdf-works.cmd`をダブルクリック**することです。最初の起動時のみ、PCのPythonから専用の`.venv`を作り、PySide6とPyMuPDFをインストールします。最初のセットアップにはインターネットが必要です。WindowsへPythonが未インストールなら、先にPython 3.11以上をインストールしてください。

Gitで更新する場合は、既存のクローンのPowerShellから次を実行します。ローカルに未コミット変更がある場合は先に保全してください。

```powershell
git fetch origin
git switch main
git pull --ff-only origin main
.\start-pdf-works.cmd
```

手動で依存関係を修復したい場合は `setup-pdf-works.cmd`を実行します。起動用コマンドファイルは**ユーザーが自分のPCで実行する**もので、GitHub側からPCへ自動インストールはしません。起動用のコマンドウィンドウはアプリ終了まで表示されます。

## A/B縮尺合わせ（採点用のスキャン補正）

「A/B 縮尺合わせ」で**取り込み側Aと固定見本Bの1組**を選び、並列表示・半透明重ね表示でAの倍率（0.1%刻み）とX/Y位置を調整できます。調整結果は、Bのページサイズで**Aだけ**新しいPDFに保存できます。複数ページのAは一括して同じ変形を適用します。元PDFは上書きしません。

[操作手順と安全上の制限](docs/ALIGNMENT_PAIR.md)

[Windowsでの人工40ページ受入手順](docs/BETA_RUN.md) / [変更履歴](docs/CHANGELOG.md)

**実装**：傾き微調整（選択ページごとに−10.0°～+10.0°、0.1°刻みの直接入力・左右ボタン、Undo、別名保存）。本文・画像をベクターのまま保持します。微調整ページに注釈・リンク・フォームがある場合は情報欠落を防ぐため保存を拒否し、編集状態のまま抽出・分割・ROI出力・最適化する場合はいったん別名保存して開き直す必要があります。

**未実装**：OCR、ドラッグ操作でのページ並べ替え、画像劣化を伴う強い圧縮。電子署名・フォーム・暗号化・添付付きPDFの品質維持最適化は安全のため対象外です。既存ファイルや原本への無断上書きを禁止しています。

## フォントと文字の太さ（beta）

- **Zen Maru Gothic** をQtが直接読み込み、Windowsへのフォントインストール不要。
- フォントを使う場合は初回だけ `.\.venv\Scripts\python.exe scripts/install_fonts.py` を実行（起動に必須ではなく、未導入時はWindows標準の代替フォント）。公式OFL配布元から3ウェイトをチェックサム検証付きで取得。
- PDF編集はオフライン。アップデートの確認・取得時のみインターネット接続が必要。上部「文字」で **400 / 500（標準）/ 700** を比較し、設定を保持。
- フォントファイルはGitHubに保存せず、配布時はOFLライセンスを同梱。
- 詳細：[文字の視認性評価](docs/TYPOGRAPHY_EVALUATION.md)。Windows Actions上ではQt自動試験を実施済みですが、利用者PCでの表示・DPI確認は未完了です。

## Windows EXE評価版・更新機構

Windows上で `scripts/build_windows_preview.ps1` を実行すると、個人利用向けのEXE評価版をビルドできます。アプリ内の「アップデート」機構、旧版保存数、配布条件は [更新仕様](docs/UPDATE.md) を参照してください。公開EXEの配布・更新用Releaseは同梱依存の告知と対応ソースを確認した後に実施します。

## ライセンス

PDF Worksのアプリ本体と本リポジトリで制作したアイコンは [GNU Affero General Public License version 3（AGPL-3.0-only）](LICENSE) で提供します。第三者ライブラリ・フォント等には各々のライセンスが適用されます。[配布方針と依存ライセンス](docs/LICENSING.md)を参照してください。

### 次期候補 v5.0.14
公開版 v5.0.13 は維持し、答案自動整列（Smart Align）を統合した候補を検証中。認識モデル非同梱。追加ネイティブ依存の再配布条件・本体更新・Setup互換性・正式署名を別々に確認し、未承認成果物は公開しない。

### Smart Align v5.0.18 evaluation candidate
The new integrated answer-sorting UI includes a hash-pinned built-in MNIST-12 model in evaluation builds. No runtime download or answer-image upload. All recognition suggestions require explicit review. Model and native runtime redistribution review are pending; the current public application is unchanged. See docs/SMART_ALIGN_NUMERAL_RESEARCH.md and third_party/smart_align/mnist-12/PROVENANCE.md.
