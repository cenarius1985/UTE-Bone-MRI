"""Compile a test-only entry point. No WSL commands or real volumes."""
from pathlib import Path
from tempfile import TemporaryDirectory
import os
import subprocess

base = Path(__file__).resolve().parent
with TemporaryDirectory() as work:
    compiler = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    exe = Path(work) / "test.exe"
    subprocess.run([compiler, "/nologo", "/codepage:65001", "/main:StorageTest",
                    "/r:System.IO.Compression.dll", "/r:System.IO.Compression.FileSystem.dll",
                    "/r:System.Windows.Forms.dll", "/out:" + str(exe),
                    *[base / name for name in ("Launcher.cs","Wsl.cs","Storage.cs","StorageTest.cs")]],check=True)
    subprocess.run([exe,work],check=True)
