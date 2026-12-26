#!/bin/bash
# This file runs only inside the dedicated MRI-US Ubuntu distribution.
set -euo pipefail
export PATH="/usr/lib/wsl/lib:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
export DOCKER_HOST=unix:///var/run/docker.sock
unset DOCKER_CONTEXT COMPOSE_FILE
export DEBIAN_FRONTEND=noninteractive
action=${1:-start}
say() { if [[ $language == es ]]; then echo "$2"; else echo "$1"; fi; }
language=${2:-en}
case "$language" in en|es) ;; *) exit 2 ;; esac
case "$action" in start|build|stop|backup|probe) ;; *) exit 2 ;; esac
[[ ${WSL_DISTRO_NAME:-} =~ ^MRI-US(-[a-f0-9]{32})?$ && $EUID == 0 && -f .mri-us-docker ]] || {
    say "Run this from the private MRI-US distribution and installation folder." "Se requiere la distribución privada MRI-US y la carpeta de instalación." >&2
    exit 1
}

# Preserve container paths and remap the host volume on every launch.
selection=.mri-storage
if [[ $action == probe ]]; then selection=.mri-storage.pending; fi
storage=$(wslpath -u "$(cat "$selection")")
[[ -n $storage && -d "$storage/resultados" && -f "$storage/.mri-us/.env.local" ]] || exit 3
export MRI_RESULTS_ROOT="$storage/resultados"
export MRI_HOST_RESULTS_ROOT="$(wslpath -m "$MRI_RESULTS_ROOT")"

if ! command -v dockerd >/dev/null || ! docker compose version >/dev/null 2>&1 || ! command -v curl >/dev/null; then
    apt-get update
    apt-get install -y ca-certificates curl gnupg iproute2 docker.io docker-compose-v2 docker-buildx
fi

gpu=0
if [[ -e /dev/dxg ]] && nvidia-smi -L 2>/dev/null | grep -q GPU; then
    gpu=1
    if ! command -v nvidia-ctk >/dev/null; then
        install -d /etc/apt/keyrings
        curl -fsSL https://nvidia.github.io/libnvidia-container/gpgkey |
            gpg --batch --yes --dearmor -o /etc/apt/keyrings/mri-nvidia.gpg
        echo 'deb [signed-by=/etc/apt/keyrings/mri-nvidia.gpg] https://nvidia.github.io/libnvidia-container/stable/deb/amd64 /' > /etc/apt/sources.list.d/mri-nvidia.list
        apt-get update
        apt-get install -y nvidia-container-toolkit
    fi
    if ! grep -q '"nvidia"' /etc/docker/daemon.json 2>/dev/null; then
        nvidia-ctk runtime configure --runtime=docker
        service docker restart
    fi
fi

docker info >/dev/null 2>&1 || service docker start
for i in {1..30}; do
    if docker info >/dev/null 2>&1; then break; fi
    sleep 2
done
docker info >/dev/null
# On WSL NAT, the Windows host is reached via the default gateway.
gateway=$(ip -4 route show default | awk 'NR==1 {print $3}')
export MRI_HOST_GATEWAY=${gateway:-host-gateway}
compose=(docker compose --project-name mri-us --env-file .env.local -f docker-compose.yml)
if ((gpu)); then
    docker info --format '{{json .Runtimes}}' | grep -q nvidia
    compose+=(-f docker-compose.gpu.yml)
    say "NVIDIA GPU / CUDA profile" "Perfil GPU NVIDIA / CUDA"
else
    say "CPU profile" "Perfil CPU"
fi
"${compose[@]}" config --quiet
if [[ $action == backup ]]; then
    # Quiesce application writes before archiving. Keep MongoDB on its Linux volume.
    "${compose[@]}" stop
    "${compose[@]}" up -d --wait mongodb-diia
    backup="$storage/.mri-us/mongo-$(date -u +%Y%m%dT%H%M%SZ).archive.gz"
    "${compose[@]}" exec -T mongodb-diia sh -ec 'mongodump --username "$MONGO_INITDB_ROOT_USERNAME" --password "$MONGO_INITDB_ROOT_PASSWORD" --authenticationDatabase admin --db "$MONGO_INITDB_DATABASE" --archive --gzip' > "$backup.partial"
    test -s "$backup.partial"
    mv "$backup.partial" "$backup"
    "${compose[@]}" stop
    echo "Backup / Respaldo: $backup"
    exit 0
fi
if [[ $action == stop ]]; then
    "${compose[@]}" stop
    exit
fi
if [[ $action == build ]]; then
    "${compose[@]}" build
    rm -f .build-pending
fi
if [[ $action == probe ]]; then
    "${compose[@]}" up -d --wait --wait-timeout 900
    for service in reconstruction-api tricomponent-api mapas-t2-api segmentacion-api nginx; do
        id=$("${compose[@]}" ps -q "$service")
        docker inspect --format '{{range .Mounts}}{{println .Source}}{{end}}' "$id" |
            grep -Fx "$MRI_RESULTS_ROOT/reconstruccion_radial/resultados" >/dev/null
    done
    "${compose[@]}" exec -T mongodb-diia sh -ec 'mongosh --quiet -u "$MONGO_INITDB_ROOT_USERNAME" -p "$MONGO_INITDB_ROOT_PASSWORD" --authenticationDatabase admin --eval "db.adminCommand({ping:1})"'
    curl -fsS --retry 8 --retry-delay 3 --max-time 15 http://localhost:5770/ >/dev/null
    exit 0
fi
"${compose[@]}" up -d
# Re-resolve services after a partial upgrade.
"${compose[@]}" exec -T nginx nginx -s reload
for i in {1..120}; do
    if curl -fsS --max-time 3 http://localhost:5770/ >/dev/null 2>&1; then
        say "MRI-US ready at http://localhost:5770/" "MRI-US disponible en http://localhost:5770/"
        /mnt/c/Windows/explorer.exe "http://localhost:5770/admin/default?lang=$language" || true
        # Keep the WSL session alive until the project is stopped.
        while [[ -n $("${compose[@]}" ps -q --status running nginx) ]]; do sleep 15; done
        exit
    fi
    sleep 3
done
"${compose[@]}" ps -a
say "Server timeout. Check Docker logs." "El servidor no respondió a tiempo. Consulta los registros de Docker." >&2
exit 1
