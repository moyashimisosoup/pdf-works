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
using Microsoft.Win32;

[assembly:System.Reflection.AssemblyTitle("PDF Works Setup")]
[assembly:System.Reflection.AssemblyDescription("PDF Works online installer")]
[assembly:System.Reflection.AssemblyProduct("PDF Works")]
[assembly:System.Reflection.AssemblyCompany("PDF Works contributors")]
[assembly:System.Reflection.AssemblyVersion("1.0.4.0")]
[assembly:System.Reflection.AssemblyFileVersion("1.0.4.0")]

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
        // Follow the Windows proxy setting (manual, PAC or automatic detection).
        // Never send Windows credentials to a proxy; TLS and the published hash
        // checks stay the same. Tests replace the source.
        internal static Func<IWebProxy> SystemProxy=WebRequest.GetSystemWebProxy;
        internal static HttpWebRequest Prepare(Uri uri) {
            var req=(HttpWebRequest)WebRequest.Create(uri);
            req.AllowAutoRedirect=false;req.Timeout=15000;req.ReadWriteTimeout=20000;
            req.UserAgent="PDFWorks-Setup/1.0";req.UseDefaultCredentials=false;
            req.Credentials=null;req.Proxy=SystemProxy();req.AutomaticDecompression=DecompressionMethods.None;
            return req;
        }
        static HttpWebResponse Send(HttpWebRequest req) {
            try {return (HttpWebResponse)req.GetResponse();}
            catch(WebException ex) {
                var answer=ex.Response as HttpWebResponse;
                bool login=answer!=null && answer.StatusCode==HttpStatusCode.ProxyAuthenticationRequired;
                if(ex.Response!=null)ex.Response.Close();
                if(login)throw new IOException("プロキシがユーザー名とパスワードを求めています。Setupは認証の必要なプロキシに対応していません。ZIP版をブラウザで取得するか、別のネットワークで実行してください。",ex);
                if(ex.Status==WebExceptionStatus.ProxyNameResolutionFailure)
                    throw new IOException("プロキシに接続できません。Windowsのプロキシ設定を確認してください。",ex);
                throw;
            }
        }
        // No credentials, cookies or redirects to unapproved hosts. Bounded response,
        // bounded redirects, socket deadlines, user cancellation and total deadline.
        internal static void Receive(string url,Stream output,long max,CancellationToken cancel,Action<long> progress) {
            var clock=Stopwatch.StartNew();
            var uri=new Uri(url);
            for (int redirects=0;redirects<=5;redirects++) {
                cancel.ThrowIfCancellationRequested();ValidateUrl(uri);
                var req=Prepare(uri);
                using(cancel.Register(()=>req.Abort()))
                using(var response=Send(req)) {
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
        const string Receipt = ".pdfworks-setup-owner.txt";
        const string Key = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\PDFWorks-APP005";
        const string Owner = "PDFWorks-APP005-setup-v1";
        internal static bool Existing {get {return Guard.Exists(Target);}}
        static bool OwnLink(string path, string exe) {
            Guard.CheckExisting(path);
            if(!File.Exists(path))return false;
            dynamic shell=null,link=null;
            try {
                shell=Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
                link=shell.CreateShortcut(path);
                return String.Equals((string)link.TargetPath,exe,StringComparison.OrdinalIgnoreCase)
                    && String.IsNullOrEmpty((string)link.Arguments);
            } finally {
                if(link!=null)Marshal.FinalReleaseComObject(link);
                if(shell!=null)Marshal.FinalReleaseComObject(shell);
            }
        }
        internal static bool Registered() {
            using(var key=Registry.CurrentUser.OpenSubKey(Key)) {
                return key!=null && String.Equals(key.GetValue("InstallLocation") as string,Target,StringComparison.OrdinalIgnoreCase)
                    && key.GetValue("PDFWorksOwner") as string==Owner;
            }
        }
        static string[] SafeFiles(string root) {
            Guard.CheckExisting(root);
            var result=new List<string>();var pending=new Stack<string>();pending.Push(root);
            int count=0;
            while(pending.Count>0) {
                string dir=pending.Pop();Guard.CheckExisting(dir);
                foreach(string file in Directory.EnumerateFileSystemEntries(dir)) {
                    if(++count>10000)throw new IOException("ファイル数が上限を超えました。");
                    Guard.CheckExisting(file);
                    if(Directory.Exists(file))pending.Push(file);else result.Add(file);
                }
            }
            return result.ToArray();
        }
        static bool HasReceipt() {
            string receipt=Path.Combine(Target,Receipt);
            Guard.CheckExisting(receipt);
            return Registered() && File.Exists(receipt) && new FileInfo(receipt).Length<1024
                && File.ReadAllText(receipt)==Owner;
        }
        static bool Legacy() {
            // Setup 1.0.1 had no ownership receipt. Require its stable
            // Programs shortcut and installer-owned exact icon. Never delete
            // legacy contents; preserve the entire directory during migration.
            string ico=Path.Combine(Target,"PDFWorks.ico");
            Guard.CheckExisting(ico);
            if(!Directory.Exists(Path.Combine(Target,"_internal")) || !File.Exists(ico)
               || new FileInfo(ico).Length>500000 || !OwnLink(Link(false),Path.Combine(Target,Package.Exe)))return false;
            using(var stream=typeof(Installer).Assembly.GetManifestResourceStream("PdfWorksSetup.AppIcon"))
            using(var hash=SHA256.Create()) {
                string expected=BitConverter.ToString(hash.ComputeHash(stream)).Replace("-","").ToLowerInvariant();
                return Package.HashFile(ico)==expected;
            }
        }
        static void VerifyOwned(bool allowLegacy) {
            if(!Directory.Exists(Target))throw new IOException("既存の導入先がフォルダではありません。");
            SafeFiles(Target);
            if(!HasReceipt() && !(allowLegacy && Legacy()))
                throw new IOException("PDF Worksの正規導入先と確認できません。既存ファイルは変更しません。ZIP版を別フォルダで使用してください。");
        }
        static void CheckVersion(Offer offer) {
            var best=Package.VersionOf(offer.Tag);
            string versions=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"PDF Works","versions");
            Guard.CheckExisting(versions);
            if(Directory.Exists(versions)) {
                foreach(string dir in Directory.EnumerateDirectories(versions)) {
                    var m=Regex.Match(Path.GetFileName(dir),@"\A(v\d{1,5}\.\d{1,5}\.\d{1,5}-preview)-[a-f0-9]{32}\z");
                    if(m.Success && Package.VersionOf(m.Groups[1].Value)>best)throw new IOException("より新しい管理版があります。降格は行いません。");
                }
            }
            using(var key=Registry.CurrentUser.OpenSubKey(Key)) {
                var installed=key==null?null:Package.VersionOf(key.GetValue("DisplayVersion") as string);
                if(installed!=null && installed>best)throw new IOException("より新しい登録版があります。");
            }
        }
        static string Register(Offer offer) {
            // Separate maintenance executable remains callable when the app is damaged.
            string data=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"PDF Works","maintenance");
            Guard.CheckExisting(data);Directory.CreateDirectory(data);
            string dir=Path.Combine(data,Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(dir);Guard.CheckExisting(dir);
            string setup=Path.Combine(dir,"PDFWorks-Setup.exe");
            File.Copy(Application.ExecutablePath,setup,false);
            if(Package.HashFile(setup)!=Package.HashFile(Application.ExecutablePath))throw new IOException("メンテナンス本体の検証失敗");
            using(var key=Registry.CurrentUser.CreateSubKey(Key)) {
                if(key==null)throw new IOException("Windowsへの登録に失敗しました。");
                key.SetValue("PDFWorksOwner",Owner);
                key.SetValue("DisplayName","PDF Works");
                key.SetValue("DisplayVersion",offer.Tag);
                key.SetValue("Publisher","PDF Works contributors");
                key.SetValue("InstallLocation",Target);
                key.SetValue("DisplayIcon",Path.Combine(Target,"PDFWorks.ico"));
                key.SetValue("UninstallString","\""+setup+"\" --uninstall-ui");
                key.SetValue("ModifyPath","\""+setup+"\"");
                key.SetValue("NoModify",0,RegistryValueKind.DWord);
                key.SetValue("NoRepair",1,RegistryValueKind.DWord);
            }
            return setup;
        }
        internal static void Preflight(bool desktop, bool repair=false) {
            if(!Environment.Is64BitOperatingSystem)throw new InvalidOperationException("Windows x64 が必要です。");
            string local=Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            if(String.IsNullOrWhiteSpace(local)||!Directory.Exists(local))throw new IOException("ユーザーフォルダが見つかりません。");
            Guard.CheckExisting(Target);
            using(var key=Registry.CurrentUser.OpenSubKey(Key)) {
                if(key!=null && !Registered())throw new IOException("異なるWindows登録を変更しません。");
            }
            if(Existing) { if(!repair)throw new IOException("既存の導入があります。修復・更新を選択してください。"); VerifyOwned(true); }
            else if(repair)throw new IOException("既存導入が見つかりません。新規導入を選択してください。");
            foreach(var path in desktop?new[]{Link(false),Link(true)}:new[]{Link(false)}) {
                Guard.CheckExisting(path);
                if(!Directory.Exists(Path.GetDirectoryName(path)) || (Guard.Exists(path)&&!OwnLink(path,Path.Combine(Target,Package.Exe))))throw new IOException("無関係のショートカットは変更しません。登録先を確認してください。");
            }
        }
        static void MakeLink(string link,string exe) {
            Guard.CheckExisting(link);
            if(OwnLink(link,exe))return;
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
        // Repair and uninstall keep the previous program folder under a new name.
        // Only folders holding nothing but distributed program files qualify.
        internal static List<string> OldCopies(string parent,out int kept) {
            var result=new List<string>();kept=0;
            if(!Directory.Exists(parent))return result;
            foreach(string dir in Directory.EnumerateDirectories(parent)) {
                if(!Regex.IsMatch(Path.GetFileName(dir),@"\A\.pdfworks-(backup|uninstalled)-[0-9a-f]{32}\z"))continue;
                try {
                    var names=SafeFiles(dir).Select(f=>f.Substring(dir.Length+1).Replace('\\','/')).ToArray();
                    if(names.Contains(Package.Exe) && names.All(n=>n==Receipt||n=="PDFWorks.ico"||Package.Allowed(n)))result.Add(dir);
                    else kept++;
                } catch(IOException){kept++;}catch(UnauthorizedAccessException){kept++;}
            }
            return result;
        }
        internal static long SizeOf(string dir) {return SafeFiles(dir).Sum(f=>new FileInfo(f).Length);}
        internal static string RemoveOldCopies(string parent) {
            bool created;
            using(var gate=new Mutex(false,@"Local\PDFWorks-APP005",out created)) {
                if(!created)throw new InvalidOperationException("PDF Worksを終了してから実行してください。");
                int kept,removed=0,failed=0;
                foreach(string dir in OldCopies(parent,out kept)) {
                    try {
                        // The program file goes last, so an interrupted removal is
                        // still recognised and can be finished next time.
                        string exe=Path.Combine(dir,Package.Exe);
                        foreach(string f in SafeFiles(dir))if(f!=exe){Guard.CheckExisting(f);File.Delete(f);}
                        foreach(string d in Directory.GetDirectories(dir,"*",SearchOption.AllDirectories).OrderByDescending(x=>x.Length)){Guard.CheckExisting(d);Directory.Delete(d,false);}
                        Guard.CheckExisting(exe);File.Delete(exe);Directory.Delete(dir,false);
                        removed++;
                    } catch(IOException){failed++;}catch(UnauthorizedAccessException){failed++;}
                }
                return "古い本体を"+removed+"個削除しました。"
                    +(failed>0?" 使用中などで削除できなかったものが"+failed+"個あります。":"")
                    +(kept>0?" ほかのファイルが入っているため残したものが"+kept+"個あります。":"");
            }
        }
        internal static string Uninstall() {
            bool created;
            using(var gate=new Mutex(false,@"Local\PDFWorks-APP005",out created)) {
                if(!created)throw new InvalidOperationException("PDF Worksを終了してから実行してください。");
                VerifyOwned(false);
                // Conservative uninstall: remove the installed entry from its
                // active path, preserve all contents for recovery. No arbitrary
                // deletion, including modified app files or user-created files.
                string backup=Path.Combine(Path.GetDirectoryName(Target),".pdfworks-uninstalled-"+Guid.NewGuid().ToString("N"));
                Directory.Move(Target,backup);
                string exe=Path.Combine(Target,Package.Exe);
                foreach(string link in new[]{Link(false),Link(true)}) {
                    try {if(OwnLink(link,exe))File.Delete(link);}catch(IOException){}
                    catch(UnauthorizedAccessException){}
                }
                Registry.CurrentUser.DeleteSubKeyTree(Key,false);
                return "アンインストールしました。設定・管理版・メンテナンスツールは保持しました。旧本体の保全先："+backup;
            }
        }
        internal static Offer Find(CancellationToken token) {
            return Package.Select(Package.GetText(Package.Api,4000000,token));
        }
        internal const string RuntimeHelp = "https://learn.microsoft.com/ja-jp/cpp/windows/latest-supported-vc-redist";
        internal static void CheckRuntimeRequirement(string payload, Func<Version> installed) {
            string marker=Path.Combine(payload,"_internal","legal","system-runtime-required.txt");
            if(!File.Exists(marker))return;
            if(new FileInfo(marker).Length>128)throw new InvalidDataException("ランタイム要件が不正です。");
            // Only a known exact marker is accepted. This floor is the tested
            // configuration, not a proven minimum for all native components.
            if(File.ReadAllText(marker).Trim()!="vc14-x64:14.52.37029.0")
                throw new InvalidDataException("未確認のランタイム要件です。");
            var actual=installed();
            if(actual==null || actual.CompareTo(new Version(14,52,37029,0))<0)
                throw new InvalidDataException("Microsoft Visual C++ v14 x64 ランタイムが不足しています。既存版は変更しません。Microsoft公式ページから対応する最新版を導入し、再度修復してください。\r\n"+RuntimeHelp);
        }
        internal static Version InstalledRuntime() {
            using(var hklm=RegistryKey.OpenBaseKey(RegistryHive.LocalMachine,RegistryView.Registry64))
            using(var key=hklm.OpenSubKey(@"SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64")) {
                if(key==null || !Object.Equals(key.GetValue("Installed"),1))return null;
                Version v;
                string raw=(key.GetValue("Version") as string ?? "").TrimStart('v','V');
                if(!Version.TryParse(raw,out v))return null;
                string system=Environment.SystemDirectory;
                foreach(string name in new[]{"msvcp140.dll","vcruntime140.dll","vcruntime140_1.dll","ucrtbase.dll"})
                    if(!File.Exists(Path.Combine(system,name)))return null;
                return v;
            }
        }
        internal static string Install(Offer offer,bool desktop,CancellationToken token,Action<string,int> progress,bool repair=false) {
            // Same mutex name as the existing application. Never terminate a running editor.
            bool created;
            using(var gate=new Mutex(false,@"Local\PDFWorks-APP005",out created)) {
                if(!created)throw new InvalidOperationException("PDF Worksを終了してから実行してください。");
                Preflight(desktop,repair);
                CheckVersion(offer);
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
                    CheckRuntimeRequirement(payload,InstalledRuntime);
                    token.ThrowIfCancellationRequested();progress("試験起動を確認しています…",94);
                    var psi=new ProcessStartInfo(Path.Combine(payload,Package.Exe),"--update-smoke "+offer.Tag) {UseShellExecute=false,WorkingDirectory=payload,CreateNoWindow=true};
                    psi.EnvironmentVariables["QT_QPA_PLATFORM"]="offscreen";
                    psi.EnvironmentVariables["PYINSTALLER_RESET_ENVIRONMENT"]="1";
                    using(var p=Process.Start(psi)) {
                        if(!p.WaitForExit(45000)){keepStage=true;throw new TimeoutException("試験起動が時間内に終了しませんでした。作業フォルダを保持しました。");}
                        if(p.ExitCode!=0) {
                            uint code=unchecked((uint)p.ExitCode);
                            if(code==0xC0000135u || code==0xC0000139u || code==0xC000007Bu)
                                throw new InvalidDataException("本体の起動に必要なランタイムが不足・不整合です。既存版は変更しません。Microsoft公式ページを確認してください。\r\n"+RuntimeHelp);
                            throw new InvalidDataException("本体の試験起動に失敗しました。既存版は変更しません。終了コード: "+p.ExitCode);
                        }
                    }
                    token.ThrowIfCancellationRequested();
                    Preflight(desktop,repair);
                    CheckVersion(offer);
                    Guard.CheckExisting(payload);
                    // Dedicated installer-owned icon keeps shortcuts stable even
                    // while the original launcher redirects to a newer version.
                    using(var icon=typeof(Installer).Assembly.GetManifestResourceStream("PdfWorksSetup.AppIcon")) {
                        if(icon==null || icon.Length>500000)throw new InvalidDataException("アイコンが不正です。");
                        using(var outIcon=new FileStream(Path.Combine(payload,"PDFWorks.ico"),FileMode.CreateNew,FileAccess.Write,FileShare.None))icon.CopyTo(outIcon);
                    }
                    File.WriteAllText(Path.Combine(payload,Receipt),Owner,new UTF8Encoding(false));
                    // Preserve old tree, including anything not owned by Setup.
                    // No recursive deletion of an existing installation.
                    string backup=null;
                    if(repair) {
                        backup=Path.Combine(parent,".pdfworks-backup-"+Guid.NewGuid().ToString("N"));
                        Directory.Move(Target,backup);
                    }
                    try {Directory.Move(payload,Target);installed=true;}
                    catch {
                        if(backup!=null && !Guard.Exists(Target))Directory.Move(backup,Target);
                        throw;
                    }
                    string exe=Path.Combine(Target,Package.Exe);
                    string result=repair?"最新版で修復・再導入しました。":"インストールが完了しました。";
                    if(backup!=null)result+=" 旧フォルダを保全しました："+backup;
                    try {Register(offer);}catch(Exception){result+=" Windowsへの登録に失敗しました。Setupから再修復してください。";}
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
        readonly Button remove=new Button {Text="削除",Width=90,Height=34};
        readonly Button clean=new Button {Text="古い本体を片付ける",Width=165,Height=34};
        CancellationTokenSource cancel;
        bool busy,done;
        internal SetupForm() {
            Text="PDF Works セットアップ";Icon=System.Drawing.Icon.ExtractAssociatedIcon(Application.ExecutablePath);StartPosition=FormStartPosition.CenterScreen;
            ClientSize=new Size(560,345);FormBorderStyle=FormBorderStyle.FixedDialog;MaximizeBox=false;
            Font=new Font("Meiryo UI",10);AutoScaleMode=AutoScaleMode.Dpi;
            var root=new TableLayoutPanel {Dock=DockStyle.Fill,Padding=new Padding(22),ColumnCount=1,RowCount=6};
            root.RowStyles.Add(new RowStyle(SizeType.Absolute,44));root.RowStyles.Add(new RowStyle(SizeType.Absolute,80));
            root.RowStyles.Add(new RowStyle(SizeType.Absolute,60));root.RowStyles.Add(new RowStyle(SizeType.Absolute,30));
            root.RowStyles.Add(new RowStyle(SizeType.Absolute,29));root.RowStyles.Add(new RowStyle(SizeType.Percent,100));
            root.Controls.Add(new Label {Text="PDF Works",Font=new Font("Meiryo UI",19,FontStyle.Bold),AutoSize=true},0,0);
            root.Controls.Add(status,0,1);path.Text="インストール先：\r\n"+Installer.Target;root.Controls.Add(path,0,2);
            root.Controls.Add(desktop,0,3);root.Controls.Add(bar,0,4);
            var buttons=new FlowLayoutPanel {Dock=DockStyle.Fill,FlowDirection=FlowDirection.RightToLeft};
            buttons.Controls.Add(go);buttons.Controls.Add(close);buttons.Controls.Add(remove);buttons.Controls.Add(clean);root.Controls.Add(buttons,0,5);Controls.Add(root);
            bool existing=Installer.Existing;
            go.Text=existing?"更新・修復":"インストール";
            if(existing)status.Text="既存の導入を検出しました。設定・PDFを保持して最新版で修復できます。";
            remove.Visible=existing && Installer.Registered();
            remove.Click+=(s,e)=>Remove();
            clean.Click+=(s,e)=>Clean();ShowClean();
            go.Click+=Run;close.Click+=(s,e)=>{if(busy){cancel.Cancel();status.Text="中止しています…";}else Close();};
            FormClosing+=(s,e)=>{if(busy){e.Cancel=true;cancel.Cancel();status.Text="中止しています…";}};
        }
        static string Folder {get {return Path.GetDirectoryName(Installer.Target);}}
        void ShowClean() {
            int kept;
            try {clean.Visible=Installer.OldCopies(Folder,out kept).Count>0;}
            catch(IOException){clean.Visible=false;}catch(UnauthorizedAccessException){clean.Visible=false;}
        }
        void Clean() {
            if(busy)return;
            try {
                int kept;var old=Installer.OldCopies(Folder,out kept);
                long size=old.Sum(d=>Installer.SizeOf(d));
                if(MessageBox.Show(this,"更新や削除のときに残した古い本体 "+old.Count+"個（約 "+Math.Ceiling(size/1000000.0)+" MB）を完全に削除します。元に戻せません。\r\n現在の本体、設定、PDFは変わりません。続行しますか？","PDF Works",MessageBoxButtons.YesNo,MessageBoxIcon.Warning,MessageBoxDefaultButton.Button2)!=DialogResult.Yes)return;
                status.Text=Installer.RemoveOldCopies(Folder);
            } catch(Exception ex){MessageBox.Show(this,ex.Message,"PDF Works",MessageBoxButtons.OK,MessageBoxIcon.Warning);}
            ShowClean();
        }
        void Remove() {
            if(busy)return;
            if(MessageBox.Show(this,"PDF Worksの導入登録と起動先を解除します。設定・管理版・旧本体の保全コピーは残ります。続行しますか？","PDF Works",MessageBoxButtons.YesNo,MessageBoxIcon.Warning,MessageBoxDefaultButton.Button2)!=DialogResult.Yes)return;
            try {MessageBox.Show(this,Installer.Uninstall(),"PDF Works");Close();}
            catch(Exception ex){MessageBox.Show(this,ex.Message,"PDF Works",MessageBoxButtons.OK,MessageBoxIcon.Warning);}
        }
        async void Run(object sender,EventArgs e) {
            if(done){Process.Start(new ProcessStartInfo(Path.Combine(Installer.Target,Package.Exe)){UseShellExecute=true});Close();return;}
            if(busy)return;
            busy=true;go.Enabled=false;desktop.Enabled=false;clean.Enabled=false;close.Text="中止";bar.Value=0;
            cancel=new CancellationTokenSource();var token=cancel.Token;bool shortcut=desktop.Checked;bool repair=Installer.Existing;remove.Enabled=false;
            var progress=new Progress<Tuple<string,int>>(x=>{status.Text=x.Item1;bar.Value=Math.Max(0,Math.Min(100,x.Item2));});
            Action<string,int> report=(s,n)=>((IProgress<Tuple<string,int>>)progress).Report(Tuple.Create(s,n));
            try {
                Installer.Preflight(shortcut,repair);status.Text="最新版を確認しています…";
                var offer=await Task.Run(()=>Installer.Find(token),token);
                token.ThrowIfCancellationRequested();
                if(MessageBox.Show(this,offer.Tag+"（約 "+Math.Ceiling(offer.Size/1000000.0)+" MB）を導入します。"+(repair?"\r\n旧本体フォルダを別名で保持し、起動先を切り替えます。":"")+"\r\n署名なしの評価版です。続行しますか？","PDF Works",MessageBoxButtons.YesNo,MessageBoxIcon.Information,MessageBoxDefaultButton.Button2)!=DialogResult.Yes)
                    {status.Text="インストールを中止しました。";return;}
                var result=await Task.Run(()=>Installer.Install(offer,shortcut,token,report,repair),token);
                status.Text=result;done=true;go.Text="起動する";
            } catch(Exception ex) {
                status.Text=token.IsCancellationRequested?"中止しました。既存の版は変更していません。":"インストールできませんでした。";
                if(!token.IsCancellationRequested)MessageBox.Show(this,ex.Message,"PDF Works",MessageBoxButtons.OK,MessageBoxIcon.Warning);
            } finally {busy=false;go.Enabled=true;desktop.Enabled=!done;remove.Enabled=!done;clean.Enabled=true;ShowClean();close.Text="閉じる";cancel.Dispose();}
        }
    }

    internal static class Program {
        [STAThread] static int Main(string[] args) {
            ServicePointManager.SecurityProtocol=SecurityProtocolType.Tls12;
            if(args.Length==1 && (args[0]=="--install" || args[0]=="--repair" || args[0]=="--uninstall")) {
                try {
                    if(args[0]=="--uninstall"){Console.WriteLine(Installer.Uninstall());return 0;}
                    bool repair=args[0]=="--repair";
                    Installer.Preflight(false,repair);
                    var token=CancellationToken.None;var offer=Installer.Find(token);
                    Installer.Install(offer,false,token,(s,n)=>{},repair);
                    return 0;
                }catch(Exception ex){Console.Error.WriteLine(ex.GetType().Name+": "+ex.Message);return 2;}
            }
            if(args.Length==1 && args[0]=="--uninstall-ui") {
                if(MessageBox.Show("PDF Worksの登録と起動先を解除します。設定・管理版・旧本体の保全コピーは残ります。","PDF Works",MessageBoxButtons.YesNo,MessageBoxIcon.Warning,MessageBoxDefaultButton.Button2)!=DialogResult.Yes)return 0;
                try {MessageBox.Show(Installer.Uninstall(),"PDF Works");return 0;}catch(Exception ex){MessageBox.Show(ex.Message,"PDF Works");return 2;}
            }
            if(args.Length!=0)return 2;
            Application.EnableVisualStyles();Application.SetCompatibleTextRenderingDefault(false);
            Application.Run(new SetupForm());return 0;
        }
    }
}
