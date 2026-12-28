"""Package tracked application sources with the Windows Docker launcher."""
import hashlib
import os
from pathlib import Path
import subprocess
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "dist" / "MRI-US-Docker.exe"


def package(path):
    files = subprocess.check_output([
        "git", "ls-files", "-z", "--", "backend", "frontend", "core",
        "docker-compose.yml", "docker-compose.gpu.yml", "scripts/coordinador.py",
        "README.md", "README.es.md", "LICENSE", "THIRD_PARTY.md", "SECURITY.md", "windows/README.es.md", "docs/PRD-i18n.md", "docs/qa/i18n-review.md"
    ], cwd=ROOT).decode().split("\0")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in sorted(filter(None, files)):
            src = ROOT / name
            if (src.is_symlink() or src.name.startswith(".env") or
                    src.suffix.lower() in {".pem", ".key", ".dat", ".dcm", ".sqlite3", ".npy", ".backup", ".cache", ".log", ".sqlite", ".db", ".bak"} or
                    set(src.relative_to(ROOT).parts) & {"node_modules", ".next", "llm_models", "resultados"}):
                raise ValueError("Unexpected private or generated input: " + name)
            archive.write(src, name)
        for script in ("windows/server.sh", "windows/README.md"):
            archive.writestr(script, (ROOT / script).read_bytes().replace(b"\r\n", b"\n"))
        for name in ("core/api_koma/src/episeq.jl", "core/api_reconstruccion_radial/julia/epi.jl",
                     "core/api_reconstruccion_radial/julia/twix.jl",
                     "frontend/src/components/admin/koma/EpiControls.tsx",
                     "frontend/src/i18n/en.json", "frontend/src/i18n/es.json",
                     "frontend/package.json", "frontend/tsconfig.json", "backend/package.json",
                     "core/api_llm/Dockerfile", "docker-compose.gpu.yml"):
            archive.getinfo(name)


if __name__ == "__main__":
    OUT.parent.mkdir(exist_ok=True)
    compiler = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    with tempfile.TemporaryDirectory() as td:
        payload = Path(td) / "app.zip"
        package(payload)
        subprocess.run([str(compiler), "/nologo", "/target:exe", "/platform:x64", "/optimize+",
                        "/codepage:65001", "/r:System.IO.Compression.dll",
                        "/r:System.IO.Compression.FileSystem.dll", "/r:System.Windows.Forms.dll",
                        "/resource:" + str(payload) + ",app.zip", "/out:" + str(OUT),
                        str(ROOT / "windows/Launcher.cs"), str(ROOT / "windows/Wsl.cs"), str(ROOT / "windows/Storage.cs")], check=True)
    digest = hashlib.sha256(OUT.read_bytes()).hexdigest()
    OUT.with_suffix(".exe.sha256").write_text(digest + "  " + OUT.name + "\n", encoding="ascii")
    print(OUT, digest)
