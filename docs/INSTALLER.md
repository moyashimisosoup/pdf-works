# PDF Works 初回導入 Setup 評価版
- 対象は既公開 v5.0.10-preview（9e2196f）の同一ZIP。公開asset digest/サイズを固定検証してからNSIS 3.11で自己展開EXEにする。
- 日本語、per-user、管理者権限不要、ネット接続不要、Python不要。初回は %LOCALAPPDATA%\Programs\PDF Works 固定。既存/非空先への導入、任意配置、再インストールは拒否する。スタートメニューと任意デスクトップリンク、Windowsアンインストール登録。
- 既存ポータブル版、managed versions、QSettings、利用者PDFは移行/削除しない。既存updaterはそのまま。Setupのアンインストールは既知ファイルとリンクのみ（再帰削除しない）。更新版・設定は残す。既存ショートカットがある場合は拒否。
- 既存のアプリReleaseを変更せず、別タグ setup-v5.0.10-preview で公開する。旧updaterはこのタグを無視する。
- App Factory共通仕様を参照。共通kitの評価段階を尊重して、正式導入/移行ではない。NSISはzlib/libpng、付属ライセンス全文を取得し配布、zlib圧縮使用。署名未契約/未署名。正式インストーラーの任意配置・再インストール・更新版間実機受入は未完。
- PRで実Setupのインストール、payloadハッシュ、リンク、installed EXE仮想印刷smoke、占有拒否、アンインストールと無関係ファイル保全を試験。成功後にmain統合し公開CIで再実行する。
