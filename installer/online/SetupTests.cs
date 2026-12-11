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
