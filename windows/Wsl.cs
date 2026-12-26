using System.Threading;
using System;
using System.Diagnostics;
using System.IO;
using System.Net;
using System.Security.Cryptography;
using System.Text;
using System.Windows.Forms;

partial class Launcher {
    static bool spanish;
    static string T(string en, string es) {return spanish ? es : en;}

    const string Image = "https://releases.ubuntu.com/24.04.5/ubuntu-24.04.5-wsl-amd64.wsl";
    const string Digest = "BB415D824822C4B878125729AF451A5D18FB13D1CF5CBED9A7393AD64AC6039E";

    static void Wsl(string args) {
        var start = new ProcessStartInfo(Path.Combine(Environment.SystemDirectory,"wsl.exe"),args) {
            UseShellExecute=false, WorkingDirectory=root
        };
        using(var p=Process.Start(start)) {
            if(args.Contains("server.sh build ") || args.Contains("server.sh start ")) WaitForSettings(p);
            p.WaitForExit();
            if(p.ExitCode!=0) throw new Exception(T("WSL2 failed. Check wsl --version, your connection and the log above.","Error de WSL2. Comprueba wsl --version, la red y el registro anterior."));
        }
    }

    static void EnsureEngine() {
        string disk = Path.Combine(State,"SistemaWSL");
        if (!File.Exists(Path.Combine(disk,"ext4.vhdx"))) {
            Wsl("--version");
            string archive=Path.Combine(root,"ubuntu.wsl");
            Console.WriteLine(T("Preparing Ubuntu 24.04 for WSL2...","Preparando Ubuntu 24.04 para WSL2..."));
            ServicePointManager.SecurityProtocol = SecurityProtocolType.Tls12;
            using(var client=new WebClient()) client.DownloadFile(Image,archive);
            using(var sha=SHA256.Create())
            using(var file=File.OpenRead(archive)) {
                if(BitConverter.ToString(sha.ComputeHash(file)).Replace("-","")!=Digest)
                    throw new Exception(T("Ubuntu image SHA-256 mismatch.","La imagen de Ubuntu no coincide con la suma SHA-256 prevista."));
            }
            Directory.CreateDirectory(disk);
            Wsl("--import "+Distro+" \""+disk+"\" \""+archive+"\" --version 2");
            File.Delete(archive);
        }
    }

    static string Command(string action) {
        return "-d "+Distro+" -u root --cd \""+root+"\" --exec /bin/bash windows/server.sh "+action+T(" en"," es");
    }

    [STAThread]
    static int Main(string[] args) {
        Console.OutputEncoding=Encoding.UTF8;
        try {
            if(args.Length==0) {
                var answer=MessageBox.Show("English = Yes    /    Español = No","UTE Bone MRI · Language / Idioma",MessageBoxButtons.YesNoCancel);
                if(answer==DialogResult.Cancel) return 0;
                spanish=answer==DialogResult.No;
                Console.WriteLine(T("Research only. Not for diagnosis.","Solo investigación. Sin uso diagnóstico."));
            }
            Console.WriteLine(T("MRI-US   |   Docker Engine on WSL2","MRI-US   |   Docker Engine en WSL2"));
            root=Path.GetDirectoryName(exe);
            if(args.Length>=1 && args[0]=="--settings" && File.Exists(Path.Combine(root,Marker))) {
                spanish=args.Length>1 && args[1]=="es";
                return Settings();
            }
            if((args.Length==2 || args.Length==3) && args[0]=="--verify") {
                root=Path.GetFullPath(args[1]);
                if(Directory.Exists(root)) throw new Exception(T("Choose a new temporary folder.","Usa una carpeta temporal nueva."));
                SelectStorage(args.Length==3 ? args[2] : root+" Data");
                Extract();
                LoadStorage();
                Console.WriteLine(Command("build"));
                return 0;
            }
            if(args.Length==1 && (args[0]=="--stop" || args[0]=="--prepare-uninstall") && File.Exists(Path.Combine(root,Marker))) {
                LoadStorage();
                Wsl(Command(args[0]=="--stop" ? "stop" : "backup"));
                return 0;
            }
            if(args.Length!=0) throw new Exception(T("Options: --verify folder or --stop","Opciones: --verify carpeta o --stop"));
            bool install=!File.Exists(Path.Combine(root,Marker));
            if(install) {
                using(var dialog=new FolderBrowserDialog()) {
                    dialog.Description=T("Choose an empty NTFS folder or your previous MRI-US installation.","Elige una carpeta vacía en NTFS o tu instalación anterior de MRI-US.");
                    if(dialog.ShowDialog()!=DialogResult.OK) return 0;
                    root=Path.GetFullPath(dialog.SelectedPath);
                }
                if (File.Exists(Selection)) LoadStorage();
                else using(var picker = new FolderBrowserDialog()) {
                    picker.Description=T("Choose a separate data folder. Existing MRI-US data can be reused. Keep this folder after uninstalling.",
                        "Elige otra carpeta para datos. Puedes reutilizar tus datos de MRI-US. Consérvala al desinstalar.");
                    if(picker.ShowDialog()!=DialogResult.OK) return 0;
                    SelectStorage(picker.SelectedPath);
                }
                Console.WriteLine("Data / Datos: "+storage);
                if(MessageBox.Show(T("WSL2 with Ubuntu and Docker Engine will install or update MRI-US in ","Se usará WSL2 con Ubuntu y Docker Engine para instalar o actualizar MRI-US en ")+root+T(". Internet and disk space for scientific images are required. Continue?",". Se necesita Internet y espacio para las imágenes científicas. ¿Continuar?"),
                    "MRI-US",MessageBoxButtons.YesNo)!=DialogResult.Yes) return 0;
                Extract();
                File.WriteAllText(Path.Combine(root,".build-pending"),"1");
            }
            if(!File.Exists(Path.Combine(root,".env.local"))) throw new Exception(T("Restore the .env.local file for this installation.","Restaura el archivo .env.local de esta instalación."));
            LoadStorage();
            if(!File.ReadAllText(Path.Combine(root,".env.local")).Equals(File.ReadAllText(Path.Combine(State,".env.local"))))
                throw new Exception(T("The two .env.local files differ. Check the data folder.","Los archivos .env.local difieren. Revisa la carpeta de datos."));
            using(var guard=new Mutex(false,@"Local\UTE-Bone-MRI-Migration")) {
                if(!guard.WaitOne(0)) throw new Exception(T("Migration in progress.","Migración en curso."));
                guard.ReleaseMutex();
            }
            EnsureEngine();
            Console.WriteLine(T("Initial credentials are in DEFAULT_ADMIN_USER and DEFAULT_ADMIN_PASS in .env.local.","Credenciales iniciales en DEFAULT_ADMIN_USER y DEFAULT_ADMIN_PASS de .env.local."));
            Console.WriteLine(T("Keep this window open while using the server.","Mantén esta ventana abierta mientras utilizas el servidor."));
            Wsl(Command(File.Exists(Path.Combine(root,".build-pending"))?"build":"start"));
            return 0;
        } catch(Exception e) {
            Console.Error.WriteLine(e.Message);
            if(args.Length>0 && args[0]=="--settings")
                MessageBox.Show(e.Message+"\n"+T("Check the selected folder and restart the launcher.","Comprueba la carpeta activa y vuelve a abrir el lanzador."),"UTE Bone MRI");
            if(args.Length==0) {Console.WriteLine(T("Press Enter to close.","Pulsa Entrar para cerrar."));Console.ReadLine();}
            return 1;
        }
    }
}
