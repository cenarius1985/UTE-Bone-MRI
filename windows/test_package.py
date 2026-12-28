"""Non-installing Windows smoke checks. Uses the developer's existing Compose CLI."""
from pathlib import Path
import hashlib
import json
import os
import subprocess
import tempfile

exe = Path(__file__).resolve().parents[1] / "dist" / "MRI-US-Docker.exe"
assert hashlib.sha256(exe.read_bytes()).hexdigest() == exe.with_suffix(".exe.sha256").read_text().split()[0]
with tempfile.TemporaryDirectory() as temp:
    root = Path(temp) / "MRI US Test"
    out = subprocess.check_output([exe, "--verify", root])
    assert b"-d MRI-US" in out and b"windows/server.sh build en" in out
    assert subprocess.run([exe, "--verify", root], capture_output=True).returncode != 0
    assert not any((root / d).exists() for d in ("SistemaWSL", "resultados", "llm_models", ".env"))
    assert (root / ".env.local").is_file()
    assert not list(root.rglob("*.backup"))
    assert not (root / "frontend/.firebase").exists()
    assert (root / "frontend/src/app/admin/settings/projects/page.tsx").is_file()
    for lang, source, target in [("en", "Fiable", "Reliable"), ("es", "Pore Water (PW)", "Agua de poro (PW)")]:
        catalog = json.loads((root / f"frontend/src/i18n/{lang}.json").read_text(encoding="utf8"))
        assert catalog[source] == target
    assert (root / "docs/PRD-i18n.md").is_file()
    assert b"openProjectStorage" in (root / "backend/cloud/main.js").read_bytes()
    reco = root / "core/api_reconstruccion_radial/julia"
    assert b"MRITwixTools" in (reco / "Project.toml").read_bytes()
    assert b"MRITwixTools.read_twix" in (reco / "twix.jl").read_bytes()
    assert (reco / "epi.jl").is_file()
    assert (root / "core/api_koma/src/episeq.jl").is_file()
    history = (root / "frontend/src/app/admin/secuencias-ute/page.tsx").read_text(encoding="utf8")
    assert "EpiGenerator" in history and "visibleJobs" in history
    en = json.loads((root / "frontend/src/i18n/en.json").read_text(encoding="utf8"))
    assert en["Buscar por archivo, ID, fecha o secuencia"] == "Search by file, ID, date or sequence"
    script = (root / "windows/server.sh").read_text()
    assert "docker.exe" not in script and "ollama pull" not in script
    assert "ollama pull" not in (root / "scripts/coordinador.py").read_text(encoding="utf8")
    data = Path((root / ".mri-storage").read_text(encoding="utf-8"))
    assert root not in data.parents
    sentinel = data / "resultados" / "keep.dat"
    sentinel.write_bytes(b"sample")
    envfile = (root / ".env.local").read_bytes()
    second = Path(temp) / "Reinstalled"
    subprocess.run([exe, "--verify", second, data], check=True)
    assert sentinel.read_bytes() == b"sample" and (second / ".env.local").read_bytes() == envfile
    assert subprocess.run([exe, "--verify", Path(temp)/"bad", Path(temp)/"bad"/"nested"],capture_output=True).returncode != 0
    env = dict(os.environ, PWD=str(root), MRI_HOST_GATEWAY="172.19.0.1",
               MRI_RESULTS_ROOT=str(data / "resultados"), MRI_HOST_RESULTS_ROOT=str(data / "resultados"))
    for gpu in (False, True):
        args = ["docker", "compose", "--env-file", ".env.local", "-f", "docker-compose.yml"]
        if gpu:
            args += ["-f", "docker-compose.gpu.yml"]
        conf = json.loads(subprocess.check_output(args + ["config", "--format", "json"], cwd=root, env=env))
        services = conf["services"]
        assert len(services) == 14 and "ollama" not in services
        assert all("ollama" not in str(s).lower() for s in services.values())
        assert "172.19.0.1" in str(services["llm-api"]["extra_hosts"])
        mounts = []
        for service in services.values():
            for v in service.get("volumes", []):
                if v["type"]=="bind" and "resultados" in v["source"]:
                    assert Path(v["source"]).is_relative_to(data / "resultados"), v
                    mounts.append(v)
            for k,v in service.get("environment", {}).items():
                if k.startswith("HOST_") and k.endswith("_DIR"):
                    assert Path(v).is_relative_to(data / "resultados")
        assert len(mounts) >= 25
        for service in services.values():
            if "build" in service:
                assert (Path(service["build"]["context"]) / service["build"]["dockerfile"]).is_file()
        for name in ("reconstruction-api", "mapas-t2-api", "tricomponent-api",
                     "segmentacion-api", "koma-api", "rawdata-api"):
            assert ("nvidia" in str(services[name].get("deploy", {}))) == gpu
        print("GPU" if gpu else "CPU", "Compose OK")
    print("Package OK")
