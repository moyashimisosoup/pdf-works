// PDF Works online installer evaluation. .NET Framework 4.8, Windows x64.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Net;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using System.Drawing;

[assembly:System.Reflection.AssemblyTitle("PDF Works Setup")]
[assembly:System.Reflection.AssemblyDescription("PDF Works online installer")]
[assembly:System.Reflection.AssemblyProduct("PDF Works")]
[assembly:System.Reflection.AssemblyCompany("PDF Works contributors")]
[assembly:System.Reflection.AssemblyVersion("1.0.1.0")]
[assembly:System.Reflection.AssemblyFileVersion("1.0.1.0")]

namespace PdfWorksSetup {
    internal sealed class Offer {
        public string Tag, Hash;
        public long Size;
    }

    internal static class Package {
        public const string Repo = "moyashimisosoup/pdf-works";
        public const string Asset = "pdf-works-windows-x64-preview.zip";
        public const string Exe = "PDFWorks.exe";
        public const string Api = "https://api.github.com/repos/" + Repo + "/releases?per_page=30";
        public const string Download = "https://github.com/" + Repo + "/releases/download/";
        public const long MaxZip = 250000000, MaxExpanded = 800000000;
        static readonly Regex TagPattern = new Regex(@"\Av(\d{1,5})\.(\d{1,5})\.(\d{1,5})-preview\z");
        static readonly Regex Hex = new Regex(@"\A[a-fA-F0-9]{64}\z");
        static readonly string[] Hosts = {"api.github.com","github.com","release-assets.githubusercontent.com","objects.githubusercontent.com"};

        internal static Version VersionOf(string tag) {
            Match m = TagPattern.Match(tag ?? "");
            return m.Success ? new Version(int.Parse(m.Groups[1].Value),int.Parse(m.Groups[2].Value),int.Parse(m.Groups[3].Value)) : null;
        }
        static string Str(Dictionary<string,object> d, string k) {
            object v; return d.TryGetValue(k,out v) ? v as string : null;
        }
        static bool Bool(Dictionary<string,object> d,string k) {
            object v; return d.TryGetValue(k,out v) && v is bool && (bool)v;
        }
        static object[] ArrayOf(Dictionary<string,object> d,string k) {
            object v; return d.TryGetValue(k,out v) ? v as object[] : null;
        }
        internal static Offer Select(string json) {
            var serializer = new JavaScriptSerializer { MaxJsonLength=4000000,RecursionLimit=32 };
            var rows=serializer.DeserializeObject(json) as object[];
            if (rows==null || rows.Length>30) throw new InvalidDataException("配布情報が不正です。");
            Dictionary<string,object> latest=null; Version best=null;
            foreach (var row in rows) {
                var d=row as Dictionary<string,object>;
                if (d==null || !d.ContainsKey("draft") || !d.ContainsKey("prerelease") || Bool(d,"draft") || !Bool(d,"prerelease")) continue;
                var v=VersionOf(Str(d,"tag_name"));
                if (v!=null && (best==null || v>best)) { latest=d;best=v; }
            }
            if (latest==null || best<new Version(5,0,10)) throw new InvalidDataException("対応する公開版がありません。");
            var assets=ArrayOf(latest,"assets");
            if (assets==null) throw new InvalidDataException("配布ファイル情報がありません。");
            var entries=assets.OfType<Dictionary<string,object>>().ToArray();
            var zip=entries.Where(d=>Str(d,"name")==Asset).ToArray();
            if (zip.Length!=1 || entries.Count(d=>Str(d,"name")=="SHA256SUMS.txt")!=1)
                throw new InvalidDataException("最新版の配布ファイルが揃っていません。");
            string hash=Str(zip[0],"digest")??"";
            object raw;
            if (!zip[0].TryGetValue("size",out raw) || !(raw is int || raw is long))
                throw new InvalidDataException("配布サイズが不正です。");
            long size=Convert.ToInt64(raw);
            if (size<=0 || size>MaxZip || !hash.StartsWith("sha256:",StringComparison.Ordinal) || !Hex.IsMatch(hash.Substring(7)))
                throw new InvalidDataException("配布ハッシュ・サイズが不正です。");
            string tag=Str(latest,"tag_name");
            string expected=Download+tag+"/"+Asset;
            if (Str(zip[0],"browser_download_url")!=expected)
                throw new InvalidDataException("配布URLが一致しません。");
            return new Offer {Tag=tag,Size=size,Hash=hash.Substring(7).ToLowerInvariant()};
        }

        internal static void ValidateUrl(Uri uri) {
            if (!uri.IsAbsoluteUri || uri.Scheme!="https" || uri.Port!=443 || uri.UserInfo!="" ||
                !Hosts.Contains(uri.IdnHost,StringComparer.OrdinalIgnoreCase))
                throw new InvalidDataException("許可されていない通信先です。");
        }
        // No credentials, cookies or redirects to unapproved hosts. Bounded response,
        // bounded redirects, socket deadlines, user cancellation and total deadline.
        internal static void Receive(string url,Stream output,long max,CancellationToken cancel,Action<long> progress) {
            var clock=Stopwatch.StartNew();
            var uri=new Uri(url);
            for (int redirects=0;redirects<=5;redirects++) {
                cancel.ThrowIfCancellationRequested();ValidateUrl(uri);
                var req=(HttpWebRequest)WebRequest.Create(uri);
                req.AllowAutoRedirect=false;req.Timeout=15000;req.ReadWriteTimeout=20000;
                req.UserAgent="PDFWorks-Setup/1.0";req.UseDefaultCredentials=false;
                req.Credentials=null;req.Proxy=null;req.AutomaticDecompression=DecompressionMethods.None;
                using(cancel.Register(()=>req.Abort()))
                using(var response=(HttpWebResponse)req.GetResponse()) {
                    int status=(int)response.StatusCode;
                    if (status>=300 && status<400) {
                        string location=response.Headers["Location"];
                        if (String.IsNullOrEmpty(location)) throw new InvalidDataException("転送先がありません。");
                        uri=new Uri(uri,location);continue;
                    }
                    if (status!=200 || response.ContentLength>max) throw new InvalidDataException("配布データの応答が不正です。");
                    using(var stream=response.GetResponseStream()) {
                        byte[] buffer=new byte[131072];long total=0;int n;
                        while ((n=stream.Read(buffer,0,buffer.Length))>0) {
                            cancel.ThrowIfCancellationRequested();
                            total+=n;
                            if(total>max || clock.Elapsed.TotalMinutes>10) throw new InvalidDataException("通信上限を超えました。");
                            output.Write(buffer,0,n);if(progress!=null)progress(total);
                        }
                    }
                    return;
                }
            }
            throw new InvalidDataException("転送回数が上限を超えました。");
        }
        internal static string GetText(string url,int limit,CancellationToken cancel) {
            using(var mem=new MemoryStream()) {
                Receive(url,mem,limit,cancel,null);
                return new UTF8Encoding(false,true).GetString(mem.ToArray());
            }
        }
        internal static string HashFile(string path) {
            using(var h=SHA256.Create())using(var f=File.OpenRead(path))
                return BitConverter.ToString(h.ComputeHash(f)).Replace("-","").ToLowerInvariant();
        }
        internal static bool Allowed(string name) {
            var p=name.Split('/');
            if (name!=Exe && (p.Length<2 || p[0]!="_internal")) return false;
            foreach(var part in p) {
                if (part.Length==0 || part=="." || part==".." || part.EndsWith(".") || part.EndsWith(" ") ||
                    Regex.IsMatch(part,"[<>:\"\\\\|?*\\x00-\\x1f]") ||
                    Regex.IsMatch(part,@"\A(CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])(?:\.|$)",RegexOptions.IgnoreCase))
                    return false;
            }
            return !new[]{".pdf",".docx",".xlsx",".xls",".csv",".db",".sqlite",".sqlite3"}.Contains(Path.GetExtension(name),StringComparer.OrdinalIgnoreCase);
        }
        internal static void Extract(string archive,string target,CancellationToken cancel) {
            if(Directory.Exists(target)||File.Exists(target)) throw new IOException("展開先が既に存在します。");
            Directory.CreateDirectory(target);
            Guard.CheckExisting(target);
            var seen=new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            var dirs=new Dictionary<string,string>(StringComparer.OrdinalIgnoreCase);
            long total=0;
            using(var zip=ZipFile.OpenRead(archive)) {
                if(zip.Entries.Count>8000)throw new InvalidDataException("ファイル数上限");
                foreach(var entry in zip.Entries) {
                    cancel.ThrowIfCancellationRequested();
                    string name=entry.FullName;
                    int kind=(entry.ExternalAttributes>>16)&0xF000;
                    if(!Allowed(name)||!seen.Add(name)||(kind!=0&&kind!=0x8000)||(entry.ExternalAttributes&0x400)!=0)
                        throw new InvalidDataException("安全でないZIPです。");
                    total=checked(total+entry.Length);
                    if(total>MaxExpanded)throw new InvalidDataException("展開サイズ上限");
                    var parts=name.Split('/');
                    for(int i=1;i<parts.Length;i++) {
                        string parent=String.Join("/",parts.Take(i));
                        string existing;
                        if(seen.Contains(parent) || (dirs.TryGetValue(parent,out existing)&&existing!=parent))
                            throw new InvalidDataException("ZIPパス衝突");
                        dirs[parent]=parent;
                    }
                    if(dirs.ContainsKey(name))throw new InvalidDataException("ZIPパス衝突");
                    string path=Path.GetFullPath(Path.Combine(target,name.Replace('/','\\')));
                    if(!path.StartsWith(target+Path.DirectorySeparatorChar,StringComparison.OrdinalIgnoreCase) || path.Length>=248)
                        throw new InvalidDataException("展開パスが不正です。");
                    Directory.CreateDirectory(Path.GetDirectoryName(path));
                    Guard.CheckExisting(Path.GetDirectoryName(path));
                    using(var input=entry.Open())using(var output=new FileStream(path,FileMode.CreateNew,FileAccess.Write,FileShare.None)) {
                        byte[] buffer=new byte[131072];int n;long written=0;
                        while((n=input.Read(buffer,0,buffer.Length))>0) {
                            cancel.ThrowIfCancellationRequested();written+=n;
                            if(written>entry.Length)throw new InvalidDataException("展開サイズ不一致");
                            output.Write(buffer,0,n);
                        }
                        if(written!=entry.Length)throw new InvalidDataException("展開サイズ不一致");
                    }
                }
            }
            if(!File.Exists(Path.Combine(target,Exe))||!Directory.Exists(Path.Combine(target,"_internal")))
                throw new InvalidDataException("PDF Works本体がありません。");
        }
    }

    internal static class Guard {
        internal static void CheckExisting(string path) {
            string full=Path.GetFullPath(path);
            var root=Path.GetPathRoot(full);
            if(new DriveInfo(root).DriveType!=DriveType.Fixed)throw new IOException("固定ローカルドライブのみ使用できます。");
            for(string p=full;p!=null;p=Path.GetDirectoryName(p)) {
                FileAttributes attrs;
                try { attrs=File.GetAttributes(p); }
                catch(FileNotFoundException){continue;}
                catch(DirectoryNotFoundException){continue;}
                if((attrs&FileAttributes.ReparsePoint)!=0)throw new IOException("リンク先にはインストールできません。");
            }
        }
        internal static bool Exists(string path) {
            try {File.GetAttributes(path);return true;}
            catch(FileNotFoundException){return false;}
            catch(DirectoryNotFoundException){return false;}
        }
        // Only the GUID-owned staging tree created by this run may be cleaned.
        internal static void CleanStage(string root,string stage) {
            if(Path.GetDirectoryName(stage)!=root || !Regex.IsMatch(Path.GetFileName(stage),@"\A\.pdfworks-stage-[0-9a-f]{32}\z") || !Directory.Exists(stage))return;
            CheckExisting(stage);
            var files=new List<string>();var dirs=new List<string>();var todo=new Stack<string>();todo.Push(stage);
            while(todo.Count>0) {
                string d=todo.Pop();CheckExisting(d);dirs.Add(d);
                foreach(var f in Directory.EnumerateFileSystemEntries(d)) {
                    if(files.Count+dirs.Count+todo.Count>10000)throw new IOException("作業領域の上限");
                    var attrs=File.GetAttributes(f);
                    if((attrs&FileAttributes.ReparsePoint)!=0)throw new IOException("作業領域にリンクが存在します。");
                    if((attrs&FileAttributes.Directory)!=0)todo.Push(f);else files.Add(f);
                }
            }
            foreach(string f in files){CheckExisting(f);File.Delete(f);}
            foreach(string d in dirs.OrderByDescending(x=>x.Length)){CheckExisting(d);Directory.Delete(d,false);}
        }
    }

    internal sealed class Installer {
        internal static string Target {get {return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"Programs","PDF Works");}}
        internal static string Link(bool desktop) {
            return Path.Combine(Environment.GetFolderPath(desktop?Environment.SpecialFolder.DesktopDirectory:Environment.SpecialFolder.Programs),"PDF Works.lnk");
        }
        internal static void Preflight(bool desktop) {
            if(!Environment.Is64BitOperatingSystem)throw new InvalidOperationException("Windows x64 が必要です。");
            string local=Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            if(String.IsNullOrWhiteSpace(local)||!Directory.Exists(local))throw new IOException("ユーザーフォルダが見つかりません。");
            Guard.CheckExisting(Target);
            if(Guard.Exists(Target))throw new IOException("既存のインストール先があります。PDF Works本体の「ヘルプ→更新を確認」を使用してください。上書きしません。");
            foreach(var path in desktop?new[]{Link(false),Link(true)}:new[]{Link(false)}) {
                Guard.CheckExisting(path);
                if(!Directory.Exists(Path.GetDirectoryName(path))||Guard.Exists(path))throw new IOException("既存のショートカット、または登録先を確認してください。");
            }
        }
        static void MakeLink(string link,string exe) {
            Guard.CheckExisting(link);
            if(Guard.Exists(link))throw new IOException("既存ショートカットは上書きしません。");
            string temp=Path.Combine(Path.GetDirectoryName(link),".pdfworks-"+Guid.NewGuid().ToString("N")+".lnk");
            dynamic shell=null,shortcut=null;
            try {
                shell=Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
                shortcut=shell.CreateShortcut(temp);
                shortcut.TargetPath=exe;shortcut.WorkingDirectory=Path.GetDirectoryName(exe);
                shortcut.Description="PDF Works";shortcut.IconLocation=Path.Combine(Path.GetDirectoryName(exe),"PDFWorks.ico")+",0";shortcut.Save();
                Guard.CheckExisting(temp);Guard.CheckExisting(link);File.Move(temp,link);
            } finally {
                if(shortcut!=null)Marshal.FinalReleaseComObject(shortcut);
                if(shell!=null)Marshal.FinalReleaseComObject(shell);
                if(File.Exists(temp)){Guard.CheckExisting(temp);File.Delete(temp);}
            }
        }
        internal static Offer Find(CancellationToken token) {
            return Package.Select(Package.GetText(Package.Api,4000000,token));
        }
        internal static string Install(Offer offer,bool desktop,CancellationToken token,Action<string,int> progress) {
            // Same mutex name as the existing application. Never terminate a running editor.
            bool created;
            using(var gate=new Mutex(false,@"Local\PDFWorks-APP005",out created)) {
                if(!created)throw new InvalidOperationException("PDF Worksを終了してから実行してください。");
                Preflight(desktop);
                string parent=Path.GetDirectoryName(Target);
                Directory.CreateDirectory(parent);Guard.CheckExisting(parent);
                if(new DriveInfo(Path.GetPathRoot(parent)).AvailableFreeSpace < Package.MaxExpanded+offer.Size+100000000)
                    throw new IOException("空き容量が不足しています。");
                string stage=Path.Combine(parent,".pdfworks-stage-"+Guid.NewGuid().ToString("N"));
                Directory.CreateDirectory(stage);Guard.CheckExisting(stage);
                bool installed=false, keepStage=false;
                try {
                    progress("配布ファイルを確認しています…",0);
                    string checksum=Package.GetText(Package.Download+offer.Tag+"/SHA256SUMS.txt",4096,token).Trim();
                    if(!Regex.IsMatch(checksum,@"\A"+Regex.Escape(offer.Hash)+@"[ \t]+\*?"+Regex.Escape(Package.Asset)+@"\z",RegexOptions.IgnoreCase))
                        throw new InvalidDataException("チェックサムが一致しません。");
                    string archive=Path.Combine(stage,"package.zip");
                    using(var output=new FileStream(archive,FileMode.CreateNew,FileAccess.Write,FileShare.None))
                        Package.Receive(Package.Download+offer.Tag+"/"+Package.Asset,output,offer.Size,token,
                            n=>progress("本体をダウンロードしています…",(int)(n*80/offer.Size)));
                    if(new FileInfo(archive).Length!=offer.Size||Package.HashFile(archive)!=offer.Hash)
                        throw new InvalidDataException("ダウンロードの整合性が一致しません。");
                    token.ThrowIfCancellationRequested();progress("ファイルを展開しています…",82);
                    string payload=Path.Combine(stage,"payload");
                    Package.Extract(archive,payload,token);
                    token.ThrowIfCancellationRequested();progress("試験起動を確認しています…",94);
                    var psi=new ProcessStartInfo(Path.Combine(payload,Package.Exe),"--update-smoke "+offer.Tag) {UseShellExecute=false,WorkingDirectory=payload,CreateNoWindow=true};
                    psi.EnvironmentVariables["QT_QPA_PLATFORM"]="offscreen";
                    psi.EnvironmentVariables["PYINSTALLER_RESET_ENVIRONMENT"]="1";
                    using(var p=Process.Start(psi)) {
                        if(!p.WaitForExit(45000)){keepStage=true;throw new TimeoutException("試験起動が時間内に終了しませんでした。作業フォルダを保持しました。");}
                        if(p.ExitCode!=0)throw new InvalidDataException("本体の試験起動に失敗しました。");
                    }
                    token.ThrowIfCancellationRequested();
                    Preflight(desktop);
                    Guard.CheckExisting(payload);
                    // Dedicated installer-owned icon keeps shortcuts stable even
                    // while the original launcher redirects to a newer version.
                    using(var icon=typeof(Installer).Assembly.GetManifestResourceStream("PdfWorksSetup.AppIcon")) {
                        if(icon==null || icon.Length>500000)throw new InvalidDataException("アイコンが不正です。");
                        using(var outIcon=new FileStream(Path.Combine(payload,"PDFWorks.ico"),FileMode.CreateNew,FileAccess.Write,FileShare.None))icon.CopyTo(outIcon);
                    }
                    Directory.Move(payload,Target);installed=true;
                    string exe=Path.Combine(Target,Package.Exe);
                    string result="インストールが完了しました。";
                    try {MakeLink(Link(false),exe);if(desktop)MakeLink(Link(true),exe);}
                    catch(Exception){result+=" ショートカット登録に失敗しました。本体フォルダから起動できます。";}
                    progress(result,100);
                    return result;
                } finally {
                    try {if(!keepStage)Guard.CleanStage(parent,stage);}catch(IOException){}catch(UnauthorizedAccessException){}
                    if(installed)Debug.WriteLine("Installed without touching existing managed versions.");
                }
            }
        }
    }

    internal sealed class SetupForm:Form {
        readonly Label status=new Label {AutoSize=false,Height=64,Dock=DockStyle.Top,Text="最新版を取得し、ユーザー専用フォルダへ導入します。"};
        readonly Label path=new Label {AutoSize=false,Height=52,Dock=DockStyle.Top};
        readonly ProgressBar bar=new ProgressBar {Dock=DockStyle.Top,Height=15};
        readonly CheckBox desktop=new CheckBox {Text="デスクトップにショートカットを作成",Checked=true,AutoSize=true};
        readonly Button go=new Button {Text="インストール",Width=125,Height=34};
        readonly Button close=new Button {Text="閉じる",Width=90,Height=34};
        CancellationTokenSource cancel;
        bool busy,done;
        internal SetupForm() {
            Text="PDF Works セットアップ";Icon=System.Drawing.Icon.ExtractAssociatedIcon(Application.ExecutablePath);StartPosition=FormStartPosition.CenterScreen;
            ClientSize=new Size(500,305);FormBorderStyle=FormBorderStyle.FixedDialog;MaximizeBox=false;
            Font=new Font("Meiryo UI",10);AutoScaleMode=AutoScaleMode.Dpi;
            var root=new TableLayoutPanel {Dock=DockStyle.Fill,Padding=new Padding(22),ColumnCount=1,RowCount=6};
            root.RowStyles.Add(new RowStyle(SizeType.Absolute,44));root.RowStyles.Add(new RowStyle(SizeType.Absolute,64));
            root.RowStyles.Add(new RowStyle(SizeType.Absolute,52));root.RowStyles.Add(new RowStyle(SizeType.Absolute,30));
            root.RowStyles.Add(new RowStyle(SizeType.Absolute,29));root.RowStyles.Add(new RowStyle(SizeType.Percent,100));
            root.Controls.Add(new Label {Text="PDF Works",Font=new Font("Meiryo UI",19,FontStyle.Bold),AutoSize=true},0,0);
            root.Controls.Add(status,0,1);path.Text="インストール先：\r\n"+Installer.Target;root.Controls.Add(path,0,2);
            root.Controls.Add(desktop,0,3);root.Controls.Add(bar,0,4);
            var buttons=new FlowLayoutPanel {Dock=DockStyle.Fill,FlowDirection=FlowDirection.RightToLeft};
            buttons.Controls.Add(go);buttons.Controls.Add(close);root.Controls.Add(buttons,0,5);Controls.Add(root);
            go.Click+=Run;close.Click+=(s,e)=>{if(busy){cancel.Cancel();status.Text="中止しています…";}else Close();};
            FormClosing+=(s,e)=>{if(busy){e.Cancel=true;cancel.Cancel();status.Text="中止しています…";}};
        }
        async void Run(object sender,EventArgs e) {
            if(done){Process.Start(new ProcessStartInfo(Path.Combine(Installer.Target,Package.Exe)){UseShellExecute=true});Close();return;}
            if(busy)return;
            busy=true;go.Enabled=false;desktop.Enabled=false;close.Text="中止";bar.Value=0;
            cancel=new CancellationTokenSource();var token=cancel.Token;bool shortcut=desktop.Checked;
            var progress=new Progress<Tuple<string,int>>(x=>{status.Text=x.Item1;bar.Value=Math.Max(0,Math.Min(100,x.Item2));});
            Action<string,int> report=(s,n)=>((IProgress<Tuple<string,int>>)progress).Report(Tuple.Create(s,n));
            try {
                Installer.Preflight(shortcut);status.Text="最新版を確認しています…";
                var offer=await Task.Run(()=>Installer.Find(token),token);
                token.ThrowIfCancellationRequested();
                if(MessageBox.Show(this,offer.Tag+"（約 "+Math.Ceiling(offer.Size/1000000.0)+" MB）を導入します。\r\n署名なしの評価版です。続行しますか？","PDF Works",MessageBoxButtons.YesNo,MessageBoxIcon.Information,MessageBoxDefaultButton.Button2)!=DialogResult.Yes)
                    {status.Text="インストールを中止しました。";return;}
                var result=await Task.Run(()=>Installer.Install(offer,shortcut,token,report),token);
                status.Text=result;done=true;go.Text="起動する";
            } catch(Exception ex) {
                status.Text=token.IsCancellationRequested?"中止しました。既存の版は変更していません。":"インストールできませんでした。";
                if(!token.IsCancellationRequested)MessageBox.Show(this,ex.Message,"PDF Works",MessageBoxButtons.OK,MessageBoxIcon.Warning);
            } finally {busy=false;go.Enabled=true;desktop.Enabled=!done;close.Text="閉じる";cancel.Dispose();}
        }
    }

    internal static class Program {
        [STAThread] static int Main(string[] args) {
            ServicePointManager.SecurityProtocol=SecurityProtocolType.Tls12;
            if(args.Length==1 && args[0]=="--install") {
                try {
                    Installer.Preflight(false);
                    var token=CancellationToken.None;var offer=Installer.Find(token);
                    Installer.Install(offer,false,token,(s,n)=>{});
                    return 0;
                }catch(Exception ex){Console.Error.WriteLine(ex.GetType().Name+": "+ex.Message);return 2;}
            }
            if(args.Length!=0)return 2;
            Application.EnableVisualStyles();Application.SetCompatibleTextRenderingDefault(false);
            Application.Run(new SetupForm());return 0;
        }
    }
}
