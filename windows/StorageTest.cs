using System;
using System.IO;
using System.Text;

partial class Launcher {
    public static int CheckStorage(string temp) {
        root=Path.Combine(temp,"App");
        Directory.CreateDirectory(root);
        string source=Path.Combine(temp,"Datos iniciales");
        string target=Path.Combine(temp,"Nueva ubicación");
        string busy=Path.Combine(temp,"Busy");
        Directory.CreateDirectory(Path.GetDirectoryName(Disk(source)));
        Directory.CreateDirectory(Path.Combine(source,"resultados","tricomponent_analysis"));
        Directory.CreateDirectory(target);
        Directory.CreateDirectory(busy);
        File.WriteAllText(Path.Combine(busy,"keep.txt"),"keep");
        File.WriteAllText(Path.Combine(source,".mri-us",".env.local"),"sample");
        File.WriteAllText(Disk(source),"synthetic disk");
        File.WriteAllText(Selection,source,new UTF8Encoding(false));
        string file=Path.Combine("resultados","tricomponent_analysis","roi-library.sqlite3");
        File.WriteAllText(Path.Combine(source,file),"synthetic ROI");
        try { Migrate(busy,true); return 1; } catch(IOException) {}
        if(File.ReadAllText(Selection)!=source || File.ReadAllText(Path.Combine(busy,"keep.txt"))!="keep") return 2;
        var nested=Path.Combine(source,"nested");
        Directory.CreateDirectory(nested);
        try { Migrate(nested,true); return 3; } catch(IOException) {}
        var failed=Path.Combine(temp,"Failed");
        Directory.CreateDirectory(failed);
        using(var locked=File.Open(Path.Combine(source,file),FileMode.Open,FileAccess.Read,FileShare.None)) {
            try { Migrate(failed,true); return 4; } catch(IOException) {}
        }
        if(File.ReadAllText(Selection)!=source) return 5;
        try { SelectStorage(failed); return 11; } catch(IOException) {}
        Migrate(target,true);
        LoadStorage();
        if(storage!=target || !Distro.StartsWith("MRI-US-")) return 6;
        if(Hash(Path.Combine(source,file))!=Hash(Path.Combine(target,file))) return 7;
        if(Hash(Disk(source))!=Hash(Disk(target))) return 8;
        if(File.ReadAllText(Path.Combine(State,".env.local"))!="sample") return 9;
        if(Directory.GetFiles(root,".mri-storage.previous.*").Length!=1) return 10;
        Console.WriteLine("Storage checks passed");
        return 0;
    }
}
class StorageTest {
    public static int Main(string[] args) {return Launcher.CheckStorage(args[0]);}
}
