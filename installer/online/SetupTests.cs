using System;
using System.IO;
using System.IO.Compression;
using System.Threading;
using System.Net;
namespace PdfWorksSetup {
    internal static class Tests {
        static void Check(bool v){if(!v)throw new Exception("assertion failed");}
        static void Reject(Action a){try{a();}catch(InvalidDataException){return;}throw new Exception("unsafe input accepted");}
        static string Release(string tag,bool draft,bool good){
            return "{\"tag_name\":\""+tag+"\",\"draft\":"+draft.ToString().ToLowerInvariant()+",\"prerelease\":true,\"assets\":[{\"name\":\""+Package.Asset+"\",\"size\":100,\"digest\":\"sha256:"+new string(good?'a':'z',64)+"\",\"browser_download_url\":\""+Package.Download+tag+"/"+Package.Asset+"\"},{\"name\":\"SHA256SUMS.txt\"}]}";
        }
        // A local stand-in proxy. It never forwards, so the test needs no network.
        static string AskThroughProxy(string answer,out string error) {
            var listener=new System.Net.Sockets.TcpListener(IPAddress.Loopback,0);
            listener.Start();
            string seen=null;
            var saved=Package.SystemProxy;
            var server=new Thread(()=>{
                try {
                    using(var client=listener.AcceptTcpClient()) {
                        client.ReceiveTimeout=10000;
                        var stream=client.GetStream();var text="";var buffer=new byte[4096];int n;
                        while(!text.Contains("\r\n\r\n") && (n=stream.Read(buffer,0,buffer.Length))>0)
                            text+=System.Text.Encoding.ASCII.GetString(buffer,0,n);
                        seen=text;
                        var reply=System.Text.Encoding.ASCII.GetBytes(answer);
                        stream.Write(reply,0,reply.Length);
                    }
                } catch(Exception) {}
            });
            server.IsBackground=true;server.Start();
            error=null;
            try {
                int port=((IPEndPoint)listener.LocalEndpoint).Port;
                Package.SystemProxy=()=>new WebProxy("127.0.0.1",port);
                try {Package.GetText(Package.Api,1000,CancellationToken.None);}
                catch(Exception ex){error=ex.Message;}
                server.Join(10000);
            } finally {Package.SystemProxy=saved;listener.Stop();}
            return seen;
        }
        static void CheckProxy() {
            var req=Package.Prepare(new Uri(Package.Api));
            Check(req.Proxy!=null && req.Proxy.Credentials==null && req.Credentials==null && !req.UseDefaultCredentials);
            string error;
            string seen=AskThroughProxy("HTTP/1.1 407 Proxy Authentication Required\r\nProxy-Authenticate: Basic realm=\"x\"\r\nContent-Length: 0\r\nConnection: close\r\n\r\n",out error);
            Check(seen!=null && seen.StartsWith("CONNECT api.github.com:443 "));
            Check(seen.IndexOf("Proxy-Authorization",StringComparison.OrdinalIgnoreCase)<0);
            Check(error!=null && error.Contains("プロキシがユーザー名とパスワードを求めています"));
            seen=AskThroughProxy("HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\nConnection: close\r\n\r\n",out error);
            Check(seen!=null && error!=null && !error.Contains("ユーザー名"));
            Console.WriteLine("Windows proxy used without credentials; login request explained.");
        }
        static int Main(string[] args){
            if(args.Length==2 && args[0]=="--verify-runtime-payload" && Environment.GetEnvironmentVariable("GITHUB_ACTIONS")=="true") {
                Check(File.Exists(Path.Combine(args[1],"_internal","legal","system-runtime-required.txt")));
                Installer.CheckRuntimeRequirement(args[1],Installer.InstalledRuntime);
                Console.WriteLine("Actual extracted package runtime requirement accepted on this CI runner.");
                return 0;
            }
            if(args.Length!=0)return 2;
            Check(Package.Select("["+Release("v5.0.10-preview",false,true)+","+Release("v5.0.9-preview",false,true)+","+Release("v5.0.99-preview",true,true)+","+Release("setup-v99.0.0-preview",false,true)+"]").Tag=="v5.0.10-preview");
            Reject(()=>Package.Select("["+Release("v5.0.11-preview",false,false)+","+Release("v5.0.10-preview",false,true)+"]"));
            Reject(()=>Package.ValidateUrl(new Uri("http://github.com/")));
            Reject(()=>Package.ValidateUrl(new Uri("https://github.com.example.org/")));
            Reject(()=>Package.ValidateUrl(new Uri("https://user@github.com/")));
            foreach(string n in new[]{"../a","_internal/../x","_internal/CON.txt","_internal/a.pdf","_internal/abc:stream","_internal/COM¹.txt","_internal/a. ","_internal/","_internal/a\\b"})Check(!Package.Allowed(n));
            Check(Package.Allowed("PDFWorks.exe")&&Package.Allowed("_internal/a.dll"));
            ServicePointManager.SecurityProtocol=SecurityProtocolType.Tls12;
            CheckProxy();
            string parent=Path.Combine(Path.GetTempPath(),"pdfworks-test-"+Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(parent);
            try {
                string archive=Path.Combine(parent,"sample.zip");
                using(var z=ZipFile.Open(archive,ZipArchiveMode.Create)) {
                    z.CreateEntry("PDFWorks.exe");
                    z.CreateEntry("_internal/a.dll");
                }
                Package.Extract(archive,Path.Combine(parent,"good"),CancellationToken.None);
                Check(File.Exists(Path.Combine(parent,"good","PDFWorks.exe")));
                string payload=Path.Combine(parent,"good");
                Installer.CheckRuntimeRequirement(payload,()=>null); // legacy package
                string legal=Path.Combine(payload,"_internal","legal");Directory.CreateDirectory(legal);
                string marker=Path.Combine(legal,"system-runtime-required.txt");
                File.WriteAllText(marker,"vc14-x64:14.52.37029.0");
                string canary=Path.Combine(parent,"existing-install.txt");File.WriteAllText(canary,"keep");
                Reject(()=>Installer.CheckRuntimeRequirement(payload,()=>null));
                Reject(()=>Installer.CheckRuntimeRequirement(payload,()=>new Version(14,44,35211,0)));
                Installer.CheckRuntimeRequirement(payload,()=>new Version(14,52,37029,0));
                Installer.CheckRuntimeRequirement(payload,()=>new Version(14,53,0,0));
                Check(File.ReadAllText(canary)=="keep");
                File.WriteAllText(marker,"unexpected");
                Reject(()=>Installer.CheckRuntimeRequirement(payload,()=>new Version(99,0)));
                Console.WriteLine("Missing, old, valid and unknown runtime requirements tested; canary preserved.");
                using(var z=ZipFile.Open(archive,ZipArchiveMode.Update))z.CreateEntry("_internal/A.dll");
                Reject(()=>Package.Extract(archive,Path.Combine(parent,"bad"),CancellationToken.None));
            }finally{Directory.Delete(parent,true);}
            Console.WriteLine("Version, host, hash, archive paths and collision tests passed.");
            return 0;
        }
    }
}
