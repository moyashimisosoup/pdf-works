# pdf-works

**Lightweight PDF workbench for Windows**  
軽量・高速・シンプルなPDF編集と、全ページ共通領域の切り出し・一覧化を目指すWindowsデスクトップアプリ。

> **状態（2026-12-27）**：Windows用のプレビュー版です。公開中の版は[Releases](https://github.com/moyashimisosoup/pdf-works/releases)で確認できます。版ごとの変更は[変更履歴](docs/CHANGELOG.md)にあります。

## できること

- ページの編集：回転、傾きの調整、削除、複製、並べ替え（ドラッグも可）、白紙の追加、PDFの結合、元に戻す、やり直す。
- 整理するページの候補：白紙、上下逆、同じ内容のページを探して示します。削除や回転をするページは利用者が選びます。
- 書き出しと印刷：別名保存、ページの抽出と分割、PNG・JPEGへの変換、画像からのPDF作成、印刷。
- 答案の整列：番号順の並べ替えと、位置とサイズの補正。番号の読み取りは候補を示すだけで、確認は利用者が行います。
- 加工：トリミングと用紙サイズの変更、スキャンの画質補正、ページ番号と透かし、縮尺合わせ、容量の最適化。画質補正をしたページは画像になります。
- 共通範囲の切り出し：1ページで指定した範囲を全ページから切り出し、一覧で比べられます。

元のPDFは上書きしません。

できないこと：PDFの文字起こし（OCR）、手書きの漢数字の読み取り、画質を下げて容量を減らす圧縮。

確認していないこと：利用者のPCでの全機能の動作、実際の手書き答案とスキャン答案での読み取りの精度、実際のプリンターでの大量の印刷。

## 開発の原則

1. **操作の応答性を最優先**：UIをPDF描画・保存・OCRから分離し、フリーズを許容しない。
2. **必要な部分だけ処理**：ページ全体や40ページ全件を起動時に高解像度化しない。
3. **共通領域切り出しを基本機能に**：1ページ上の範囲指定を全ページの同じ相対位置へ適用し、タイル一覧・拡大・出力が可能。
4. **元PDFを保護**：編集操作は非破壊で管理し、初期動作は「名前を付けて保存」。無断上書きはしない。
5. **UIはSoft Outline**：単一オフホワイト背景、ふっくらした角丸の輪郭、単色線画アイコン、丸ゴシック系日本語フォント。
6. **自動判定は候補まで**：番号の読み取りやページの分類は候補として示し、利用者が確かめてから反映する。

## 技術構成

- UI：**PySide6 / Qt Widgets**（pywebview・ブラウザ内蔵を使わない）
- PDF：**PyMuPDF**（AGPL-3.0、配布版はPyMuPDF Lite）
- 描画処理：GUIとは分離したワーカープロセス。PDF文書オブジェクトはプロセス間で共有しない。
- 画像表示：表示中のページと画面内のタイルだけ描画し、キャッシュ容量を制限。
- 番号の読み取り：ONNX RuntimeとMNIST-12モデルを使い、PCの中だけで処理する。答案の画像は送信しない。
- 配布：Pythonの事前インストール不要なWindows x64 EXE（onedir形式）。

## ドキュメント

- [製品仕様](docs/SPEC_V5.md)
- [技術構成](docs/ARCHITECTURE.md)
- [UIデザイン](docs/UI_DESIGN.md)
- [性能・フリーズ対策](docs/PERFORMANCE.md)
- [開発計画](docs/ROADMAP.md)
- [ワークスペース再設計](docs/WORKSPACE_REDESIGN.md)
- [試験計画](docs/TEST_PLAN.md)
- [ショートカットキー](docs/KEYBOARD_SHORTCUTS.md)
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

**実装**：傾き微調整（選択ページごとに−10.0°～+10.0°、0.1°刻みの直接入力・左右ボタン、Undo、別名保存）。本文・画像をベクターのまま保持します。微調整ページに注釈・リンク・フォームがある場合は情報欠落を防ぐため保存を拒否します。傾きを調整したPDFで「条件で分割」、共通範囲の切り出し、容量の最適化を使うときは、いったん別名保存して開き直す必要があります。

電子署名、フォーム、暗号化、添付のあるPDFは、容量の最適化の対象外です。

## フォントと文字の太さ（beta）

- **Zen Maru Gothic** をQtが直接読み込み、Windowsへのフォントインストール不要。
- フォントを使う場合は初回だけ `.\.venv\Scripts\python.exe scripts/install_fonts.py` を実行（起動に必須ではなく、未導入時はWindows標準の代替フォント）。公式OFL配布元から3ウェイトをチェックサム検証付きで取得。
- PDF編集はオフライン。アップデートの確認・取得時のみインターネット接続が必要。上部「文字」で **400 / 500（標準）/ 700** を比較し、設定を保持。
- フォントファイルはGitHubに保存せず、配布時はOFLライセンスを同梱。
- 詳細：[文字の視認性評価](docs/TYPOGRAPHY_EVALUATION.md)。Windows Actions上ではQt自動試験を実施済みですが、利用者PCでの表示・DPI確認は未完了です。

## Windows EXE評価版・更新機構

Windows上で `scripts/build_windows_preview.ps1` を実行すると、個人利用向けのEXE評価版をビルドできます。アプリ内の「アップデート」機構、旧版保存数、配布条件は [更新仕様](docs/UPDATE.md) を参照してください。公開EXEの配布・更新用Releaseは同梱依存の告知と対応ソースを確認した後に実施します。

## ライセンス

PDF Worksのアプリ本体と本リポジトリで制作したアイコンは [GNU Affero General Public License version 3（AGPL-3.0-only）](LICENSE) で提供します。第三者ライブラリ・フォント等には各々のライセンスが適用されます。[配布方針と依存ライセンス](docs/LICENSING.md)を参照してください。番号の読み取りに使うMNIST-12モデルの出所と、配布条件の確認状況は[モデルの記録](third_party/smart_align/mnist-12/PROVENANCE.md)にあります。
