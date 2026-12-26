"""Exercise server decisions in an isolated Linux shell with stubbed commands."""
from pathlib import Path
import subprocess
import sys

image = sys.argv[1]
script = Path(__file__).with_name("server.sh").read_text()
stubs = """
export WSL_DISTRO_NAME=MRI-US
cd /tmp
touch .mri-us-docker .build-pending .mri-storage .mri-storage.pending
mkdir -p "/tmp/Test data/resultados" "/tmp/Test data/.mri-us"
touch "/tmp/Test data/.mri-us/.env.local"
wslpath() { echo "/tmp/Test data"; }
docker() {
    echo "docker $*" >&2
    if [[ $1 == info ]]; then echo nvidia; fi
    if [[ $1 == inspect ]]; then echo "$MRI_RESULTS_ROOT/reconstruccion_radial/resultados"; fi
    if [[ $* == *mongodump* ]]; then echo archive; fi
}
apt-get() { echo "Packages: $*" >&2; }
service() { echo "Service: $*" >&2; }
nvidia-smi() { echo 'GPU 0'; }
nvidia-ctk() { echo "Toolkit: $*" >&2; }
ip() { echo 'default via 172.23.0.1'; }
curl() { return 0; }
"""
for gpu in (True, False):
    for action in ("build", "start", "stop", "backup", "probe"):
        body = script.replace("[[ -e /dev/dxg ]]", "true" if gpu else "false")
        body = body.replace("/mnt/c/Windows/explorer.exe", "echo")
        result = subprocess.run(["docker", "run", "--rm", "--network", "none", "-i",
                                 "--entrypoint", "/bin/bash", image, "-s", "--", action, "es" if gpu else "en"],
                                input=(stubs + body).encode(), capture_output=True, timeout=30)
        log = result.stderr.decode()
        assert result.returncode == 0, log
        assert (b"Perfil GPU" if gpu else b"CPU profile") in result.stdout
        assert ("docker-compose.gpu.yml" in log) == gpu, log
        assert (" up -d" in log) == (action != "stop"), log
        assert ("yml build" in log) == (action == "build"), log
        assert ("yml stop" in log) == (action in ("stop","backup")), log
        assert "ollama" not in log.lower()
        if action in ("start", "build"):
            locale = "es" if gpu else "en"
            assert f"/admin/default?lang={locale}".encode() in result.stdout
        print("GPU" if gpu else "CPU", action, "OK")
