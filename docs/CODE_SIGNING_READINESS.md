# Code signing policy — 準備中（署名未実施）

PDF Worksは公開AGPL-3.0-onlyアプリ。正式な発行元署名は未取得。現行previewは未署名で、自己署名の評価成果物は一般公開しない。

## App Factoryとの接続契約

共通基盤の仕様: https://github.com/moyashimisosoup/app-factory/blob/main/docs/WINDOWS_BUILD_SIGNING.md
および https://github.com/moyashimisosoup/app-factory/blob/main/docs/WINDOWS_SIGNED_FEED.md

- 署名対象は当プロジェクトの PDFWorks.exe と PDFWorks-Setup.exe。第三者DLL/PYDやテストEXEは当プロジェクトの証明書で再署名しない。
- 本体のPE ProductName=PDF Works、ProductVersion/FileVersion=公開数値版.0、OriginalFilename=PDFWorks.exeをビルド時に検査。Setupは独立した版管理なので別のビルド・署名要求とする。
- 正式providerの承認、独立して確認した署名者pin、タイムスタンプ、Windows信頼チェーン・失効検証をApp Factory側と合意する。pinのネットワーク自己更新や署名なしfallbackは行わない。
- CIの信頼できるビルド→人による対象コミット・原本・配布条件の承認→provider署名→署名結果検証→最終ZIP/checksum生成→実EXEの更新/Setup検証→公開、の順。署名前ハッシュを署名済み成果物に流用しない。
- 現行Setup/updaterは公開GitHubのdigest・checksumを検査するが、独立した署名付きfeedではない。正式チャネルでは共通基盤を検証・移植する必要がある。現行公開版の安全性チェックを弱めない。

## SignPath Foundation候補

公式条件 https://signpath.org/terms 、申請 https://signpath.org/apply.html 。未契約・未申請。提供者の名称を現在の発行元とは表示しない。適格性・OSS依存/システムライブラリの扱い、公開実績、ビルド由来の検証、MFA、担当者と手動署名承認、利用者向け説明を確認。受理後のみ提供者指定の表記をREADMEとReleaseへ掲載。本人の承認なしに申請・外部成果物送信・秘密鍵設定をしない。

## プライバシー

PDF編集・答案解析はローカル処理。更新確認/取得はGitHubに接続し、通常の接続情報が相手先へ伝わる。Smart Alignのモデルは非同梱。利用者が別途取得する場合は取得先の条件を確認する。答案、番号、PDF、設定を外部送信しない。自動収集・テレメトリーを導入しない。

## 撤去方法（現行オンラインSetup 1.0.1）

Windowsの「インストールされているアプリ」への登録は現行版では未実装。手動撤去は以下の通り。ユーザーPDFや設定は削除しない。

1. 作業中のPDFを保存し、本体と更新処理を終了する。
2. Startメニュー/デスクトップのPDF Worksショートカットについて、対象が自分が導入したPDFWorks.exeであることをプロパティで確認し、不要なリンクだけを削除する。
3. エクスプローラーで `%LOCALAPPDATA%\Programs\PDF Works` を開く。自分の導入した本体であることを確認。PDFなど自分のファイルが混在する場合は先に別の場所へ保全する。アプリフォルダはまず別の場所へ移動し、必要なファイルがないことを確認してから不要なアプリファイルのみ削除する。
4. 更新版を完全に撤去したい場合は `%LOCALAPPDATA%\PDF Works\versions` も同様に所有・内容を確認し、保全してから不要なアプリファイルのみ削除する。親フォルダ全体やレジストリ、設定、他のアプリは削除しない。ZIP版は自分で展開したフォルダを同じ要領で撤去する。
5. 不明なファイル、占有中のフォルダ、リンクやリパースポイントは無理に削除しない。設定を残すので再導入時に以前の設定が見えることがある。

上記は手動手順の文書化であり、利用者実機での撤去試験・自動アンインストール登録は未完了。

## 2026-12-11 更新
Setup 1.0.2はWindows登録と独立復旧を実装・公開済み（旧本体隔離方式、完全容量回収未対応）。新規v5.0.18候補は固定MNIST-12内蔵を検証する方針に変更。モデルの再配布審査は未完。