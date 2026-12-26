using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Windows.Forms;

partial class Launcher {
    static string Pending { get { return Path.Combine(root,".mri-storage.pending"); } }
    static string Disk(string dir) { return Path.Combine(dir,".mri-us","SistemaWSL","ext4.vhdx"); }
    static string Distro {
        get {
            var path=Path.Combine(State,"distribution");
            var name=File.Exists(path) ? File.ReadAllText(path).Trim() : "MRI-US";
            if(!System.Text.RegularExpressions.Regex.IsMatch(name,@"^MRI-US(-[a-f0-9]{32})?$"))
                throw new InvalidDataException("Invalid distribution / Distribución inválida");
            return name;
        }
    }

    // Only the local user selects the destination. The web request has no parameters.
    static void WaitForSettings(Process server) {
        var dir=Path.Combine(root,".mri-control");
        Directory.CreateDirectory(dir);
        var heartbeat=Path.Combine(dir,"launcher");
        var request=Path.Combine(dir,"select");
        Process dialog=null;
        try {
            while(!server.WaitForExit(2000)) {
                if(!File.Exists(heartbeat)) {
                    using(File.Open(heartbeat, FileMode.CreateNew,FileAccess.Write)) {}
                }
                File.SetLastWriteTimeUtc(heartbeat,DateTime.UtcNow);
                if(!File.Exists(request)) continue;
                var fresh=(DateTime.UtcNow-File.GetLastWriteTimeUtc(request)).TotalSeconds<30;
                File.Delete(request);
                if(fresh && (dialog==null || dialog.HasExited))
                    dialog=Process.Start(Path.Combine(root,"MRI-US-Docker.exe"),spanish?"--settings es":"--settings en");
            }
        } finally { if(File.Exists(heartbeat)) File.Delete(heartbeat); }
    }

    static string Hash(string file) {
        using(var h=SHA256.Create())
        using(var stream=File.OpenRead(file)) return BitConverter.ToString(h.ComputeHash(stream));
    }

    static IEnumerable<string> Tree(string dir) {
        if((File.GetAttributes(dir) & FileAttributes.ReparsePoint)!=0) throw new IOException("Link / Enlace: "+dir);
        foreach(var item in Directory.EnumerateFileSystemEntries(dir)) {
            var attr=File.GetAttributes(item);
            if((attr & FileAttributes.ReparsePoint)!=0) throw new IOException("Link / Enlace: "+item);
            yield return item;
            if((attr & FileAttributes.Directory)!=0)
                foreach(var next in Tree(item)) yield return next;
        }
    }

    static void CheckDestination(string source,string target) {
        if(!Directory.Exists(target) || (File.GetAttributes(target) & FileAttributes.ReparsePoint)!=0 || Directory.GetFileSystemEntries(target).Length!=0)
            throw new IOException(T("Choose an empty destination.","Elige un destino vacío."));
        if((target+"\\").StartsWith(source+"\\",StringComparison.OrdinalIgnoreCase)
            || (source+"\\").StartsWith(target+"\\",StringComparison.OrdinalIgnoreCase))
            throw new IOException(T("Do not nest data folders.","No anides carpetas de datos."));
        long size=0;
        foreach(string sub in new[]{"resultados",".mri-us"})
            foreach(string file in Tree(Path.Combine(source,sub))) if(File.Exists(file)) size+=new FileInfo(file).Length;
        if(new DriveInfo(Path.GetPathRoot(target)).AvailableFreeSpace < size+67108864L)
            throw new IOException(T("Insufficient disk space.","Espacio insuficiente."));
    }

    static void Transfer(string source,string target) {
        CheckDestination(source,target);
        File.WriteAllText(Path.Combine(target,".migration-incomplete"),"pending");
        var files=new Dictionary<string,string>(StringComparer.OrdinalIgnoreCase);
        foreach(string sub in new[]{"resultados",".mri-us"}) {
            Directory.CreateDirectory(Path.Combine(target,sub));
            foreach(var file in Tree(Path.Combine(source,sub))) {
                string relative=file.Substring(source.Length+1);
                var dest=Path.Combine(target,relative);
                if(Directory.Exists(file)) { Directory.CreateDirectory(dest); continue; }
                Console.Write("\r"+T("Copying files: ","Copiando archivos: ")+(files.Count+1));
                File.Copy(file,dest,false);
                var digest=Hash(dest);
                if(digest!=Hash(file)) throw new IOException("SHA-256: "+relative);
                files.Add(relative,digest);
            }
        }
        // Catch edits and additions from processes outside Docker during the move.
        int count=0;
        foreach(string sub in new[]{"resultados",".mri-us"})
            foreach(var file in Tree(Path.Combine(source,sub))) {
                if(Directory.Exists(file)) continue;
                var name=file.Substring(source.Length+1);
                if(files[name]!=Hash(file)) throw new IOException("Changed / Modificado: "+name);
                count++;
            }
        if(count!=files.Count) throw new IOException("Incomplete / Incompleto");
        Console.WriteLine("\nSHA-256 OK: "+count);
    }

    static void Migrate(string target,bool fixture) {
        LoadStorage();
        string source=storage;
        string oldDistro=Distro;
        SelectStorage(target);
        target=storage;
        storage=source;
        CheckDestination(source,target);
        if(!File.Exists(Disk(source))) throw new IOException(T("Missing WSL disk.","Falta el disco WSL."));
        if(!fixture) {
            Wsl(Command("backup"));
            Wsl("--terminate "+oldDistro);
            for(int i=0;i<30;i++) {
                try { using(File.Open(Disk(source),FileMode.Open,FileAccess.Read,FileShare.None)) {} break; }
                catch(IOException) { if(i==29) throw; Thread.Sleep(1000); }
            }
        }
        string marker=Path.Combine(target,".migration-incomplete");
        Transfer(source,target);
        var next="MRI-US-"+Guid.NewGuid().ToString("N");
        File.WriteAllText(Path.Combine(target,".mri-us","distribution"),next);
        File.WriteAllText(Pending,target,new UTF8Encoding(false));
        bool registered=false;
        try {
            storage=target;
            if(!fixture) {
                Wsl("--import-in-place "+next+" \""+Disk(target)+"\"");
                registered=true;
                Wsl(Command("probe"));
            }
            File.Delete(marker);
            File.Replace(Pending,Selection,Selection+".previous."+DateTime.UtcNow.Ticks);
            Console.WriteLine(T("Storage updated: ","Datos trasladados: ")+target);
        } catch {
            if(registered) Wsl("--terminate "+next);
            storage=source;
            throw;
        }
    }

    static int Settings() {
        LoadStorage();
        using(var choice=new FolderBrowserDialog()) {
            choice.Description=T("Current folder: ","Carpeta actual: ")+storage+T(". Select a new empty folder.",". Elige un destino vacío.");
            if(choice.ShowDialog()!=DialogResult.OK) return 0;
            if(MessageBox.Show(T("Finish all jobs before continuing. Stop services and copy data, database and WSL disk? Keep the original as a backup.",
                "Termina todos los trabajos antes de continuar. ¿Detener servicios y copiar los datos, la base y el disco WSL? Se conservará el origen.")
                +"\n\n"+storage+"\n→ "+choice.SelectedPath,"UTE Bone MRI",MessageBoxButtons.YesNo)!=DialogResult.Yes) return 0;
            using(var guard=new Mutex(false,@"Local\UTE-Bone-MRI-Migration")) {
                if(!guard.WaitOne(0)) throw new Exception(T("Migration already running.","Ya hay una migración en curso."));
                try { Migrate(choice.SelectedPath,false); }
                finally { guard.ReleaseMutex(); }
            }
            Wsl(Command("start"));
        }
        return 0;
    }
}
