using System;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Net;
using System.Reflection;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Windows.Forms;

partial class Launcher {
    const string Web = "http://localhost:5770/";
    const string Marker = ".mri-us-docker";
    static string root, storage;
    static string State { get { return Path.Combine(storage,".mri-us"); } }
    static string Selection { get { return Path.Combine(root,".mri-storage"); } }

    static void SelectStorage(string selected) {
        storage = Path.GetFullPath(selected).TrimEnd(Path.DirectorySeparatorChar);
        var app = root.TrimEnd(Path.DirectorySeparatorChar) + Path.DirectorySeparatorChar;
        var data = storage + Path.DirectorySeparatorChar;
        if (data.StartsWith(app,StringComparison.OrdinalIgnoreCase) || app.StartsWith(data,StringComparison.OrdinalIgnoreCase)
            || storage.Length < 3 || storage.StartsWith(@"\\") || new DriveInfo(Path.GetPathRoot(storage)).DriveFormat != "NTFS")
            throw new Exception(T("Use separate local NTFS folders for the program and data.","Usa carpetas NTFS locales separadas para el programa y los datos."));
        if (File.Exists(Path.Combine(storage,".migration-incomplete")))
            throw new IOException(T("This migration is incomplete. Select the original folder.","Migración incompleta. Elige la carpeta original."));
        if (Directory.Exists(State) && !File.Exists(Path.Combine(State,".env.local")))
            throw new Exception(T("Restore the data folder credentials before continuing.","Recupera las credenciales de la carpeta de datos antes de continuar."));
    }

    static void LoadStorage() {
        if (!File.Exists(Selection)) throw new Exception(T("Missing storage selection.","Falta la configuración de almacenamiento."));
        SelectStorage(File.ReadAllText(Selection, Encoding.UTF8));
        if (!File.Exists(Path.Combine(State,".env.local")) || !Directory.Exists(Path.Combine(storage,"resultados")))
            throw new Exception(T("Reconnect your original data drive.","Vuelve a conectar el disco de datos original."));
    }
    static string exe = Assembly.GetExecutingAssembly().Location;

    static string Secret() {
        byte[] bytes = new byte[24];
        using (var rng = RandomNumberGenerator.Create()) rng.GetBytes(bytes);
        return BitConverter.ToString(bytes).Replace("-", "");
    }

    static void Extract() {
        Directory.CreateDirectory(root);
        if (Directory.GetFileSystemEntries(root).Length > 0 && !File.Exists(Path.Combine(root,Marker)))
            throw new Exception(T("Choose an empty folder or an installation created by this program.","Elige una carpeta vacía o una instalación creada con este programa."));
        File.WriteAllText(Path.Combine(root,Marker),"MRI-US");
        using(var stream = Assembly.GetExecutingAssembly().GetManifestResourceStream("app.zip"))
        using(var zip = new ZipArchive(stream, ZipArchiveMode.Read)) {
            foreach(var item in zip.Entries) {
                var dest = Path.GetFullPath(Path.Combine(root,item.FullName));
                if(!dest.StartsWith(root + Path.DirectorySeparatorChar,StringComparison.OrdinalIgnoreCase))
                    throw new Exception(T("Invalid path in the package.","Ruta inválida en el paquete."));
                Directory.CreateDirectory(Path.GetDirectoryName(dest));
                item.ExtractToFile(dest,true);
            }
        }
        Directory.CreateDirectory(State);
        Directory.CreateDirectory(Path.Combine(storage,"resultados"));
        File.WriteAllText(Selection,storage,new UTF8Encoding(false));
        var env = Path.Combine(State,".env.local");
        if (!File.Exists(env)) {
            var app = Secret();
            var js = Secret();
            File.WriteAllLines(env,new string[] {
                "PARSE_APP_ID="+app, "PARSE_JS_KEY="+js,"PARSE_MASTER_KEY="+Secret(),
                "NEXT_PUBLIC_PARSE_APP_ID="+app,"NEXT_PUBLIC_PARSE_JS_KEY="+js,
                "NEXT_PUBLIC_PARSE_SERVER_URL=/api/parse", "PARSE_PUBLIC_SERVER_URL="+Web+"api/parse",
                "MONGO_ROOT_USER=mriadmin","MONGO_ROOT_PASSWORD="+Secret(),"MONGO_DB=mri_db",
                "LLM_CONFIG_SECRET="+Secret(),"DEFAULT_ADMIN_USER=admin","DEFAULT_ADMIN_PASS="+Secret()
            }, new UTF8Encoding(false));
        }
        File.Copy(env,Path.Combine(root,".env.local"),true);
        string installed = Path.Combine(root,"MRI-US-Docker.exe");
        if (!String.Equals(installed,exe,StringComparison.OrdinalIgnoreCase)) File.Copy(exe,installed,true);
    }

}
