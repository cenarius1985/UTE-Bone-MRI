#!/usr/bin/env python3
"""
Coordinador Docker - MRI-US
Gestiona build, restart y reconstruccion de servicios Docker
sin eliminar volumenes para preservar datos.
"""

import os
import shutil
import subprocess
import sys

SERVICIOS = [
    "mongodb-diia",
    "backend-server",
    "frontend",
    "reconstruction-api",
    "rawdata-api",
    "sequence-api",
    "tricomponent-api",
    "mapas-t2-api",
    "segmentacion-api",
    "llm-api",
    "remote-sync-api",
    "koma-api",
    "mongo-express-diia",
    "nginx",
]

# Servicios que tienen Dockerfile propio (excluye imágenes externas y servicios sin build).
SERVICIOS_BUILD = [
    s for s in SERVICIOS
    if s not in ("mongodb-diia", "mongo-express-diia", "nginx")
]

# Reintentos adicionales por servicio si su build falla (opción 1 inteligente).
# Total de intentos por servicio = 1 (inicial) + BUILD_REINTENTOS.
BUILD_REINTENTOS = 3


def run(cmd: str, check: bool = True) -> int:
    print(f"\n{'='*60}")
    print(f"  >> {cmd}")
    print(f"{'='*60}\n")
    result = subprocess.run(cmd, shell=True)
    if check and result.returncode != 0:
        print(f"\n[ERROR] Comando fallo con codigo {result.returncode}")
        sys.exit(result.returncode)
    return result.returncode


# ── Detección GPU / CPU para koma-api ─────────────────────────────────────────
# El base docker-compose.yml es CPU-safe. La reserva NVIDIA vive en
# docker-compose.gpu.yml y SOLO se aplica si el host tiene GPU usable. Como todos
# los `docker compose` de este script heredan os.environ, basta con setear
# COMPOSE_FILE una vez para que build/up/restart/logs usen el perfil correcto.


def _hay_gpu_nvidia() -> bool:
    """True solo si hay GPU NVIDIA usable Y el runtime nvidia está en Docker.

    Escape manual: KOMA_FORCE_MODE=gpu|cpu fuerza el modo sin detección.
    """
    forzado = os.environ.get("KOMA_FORCE_MODE", "").lower()
    if forzado in ("cpu", "gpu"):
        return forzado == "gpu"
    # 1) nvidia-smi presente y lista al menos una GPU
    if not shutil.which("nvidia-smi"):
        return False
    smi = subprocess.run("nvidia-smi -L", shell=True, capture_output=True, text=True)
    if smi.returncode != 0 or "GPU" not in (smi.stdout or ""):
        return False
    # 2) Docker tiene el runtime nvidia operativo
    info = subprocess.run(
        'docker info --format "{{json .Runtimes}}"',
        shell=True, capture_output=True, text=True,
    )
    return "nvidia" in (info.stdout or "")


def configurar_compose() -> str:
    """Detecta GPU y fija COMPOSE_FILE (base + override gpu si corresponde)."""
    archivos = ["docker-compose.yml"]
    gpu = _hay_gpu_nvidia()
    if gpu:
        archivos.append("docker-compose.gpu.yml")
    os.environ["COMPOSE_FILE"] = os.pathsep.join(archivos)
    modo = "GPU" if gpu else "CPU"
    print(f"[MODO] koma-api -> {modo}  (COMPOSE_FILE={os.environ['COMPOSE_FILE']})")
    return modo


def menu():
    print("""
╔══════════════════════════════════════════════════════════╗
║           COORDINADOR DOCKER - MRI-US                    ║
╠══════════════════════════════════════════════════════════╣
║                                                          ║
║  1) Reconstruir TODO sin cache                           ║
║  2) Reconstruir un servicio especifico sin cache         ║
║  3) Reiniciar todos los servicios (sin perder datos)     ║
║  4) Reiniciar un servicio especifico                     ║
║  5) Ver estado de los servicios                          ║
║  6) Ver logs de un servicio                              ║
║  7) Detener todos los servicios (sin eliminar volumenes) ║
║  8) Levantar todos los servicios                         ║
║  9) Configurar IA externa (Ollama / LM Studio)           ║
║ 10) Recargar nginx (aplicar cambios de rutas/proxy)      ║
║  0) Salir                                                ║
║                                                          ║
╚══════════════════════════════════════════════════════════╝
""")


def elegir_servicio() -> str:
    print("\nServicios disponibles:")
    for i, s in enumerate(SERVICIOS, 1):
        print(f"  {i}) {s}")
    try:
        idx = int(input("\nElige servicio (numero): ")) - 1
        if 0 <= idx < len(SERVICIOS):
            return SERVICIOS[idx]
    except (ValueError, IndexError):
        pass
    print("[ERROR] Seleccion invalida")
    sys.exit(1)


def _build_service(svc: str, no_cache: bool) -> int:
    """Construye un único servicio. Devuelve el returncode (0 = OK). No aborta."""
    flag = "--no-cache " if no_cache else ""
    return run(f"docker compose build {flag}{svc}", check=False)


def _build_all_smart() -> tuple[list, list]:
    """
    Build INTELIGENTE servicio por servicio (secuencial, no paralelo):
      - Cada servicio se construye de forma aislada → si uno falla NO cancela
        ni reinicia a los demás; se continúa con los que faltan.
      - Reintenta SOLO el servicio que falló, hasta BUILD_REINTENTOS veces.
      - 1er intento: --no-cache (build limpio para entrega).
        Reintentos: SIN --no-cache → reaprovecha las capas que ya se completaron
        (no comienza de cero; típicamente solo re-ejecuta el pip que falló).

    Returns:
        (ok, fallidos): listas de nombres de servicio.
    """
    import time

    ok: list = []
    fallidos: list = []
    total = len(SERVICIOS_BUILD)

    for i, svc in enumerate(SERVICIOS_BUILD, 1):
        print(f"\n########## [{i}/{total}] BUILD: {svc} ##########")
        exito = False
        for intento in range(0, BUILD_REINTENTOS + 1):
            no_cache = (intento == 0)
            etiqueta = "--no-cache" if no_cache else f"reintento {intento}/{BUILD_REINTENTOS} (con caché, resume)"
            print(f"\n[BUILD] {svc} — {etiqueta}")
            rc = _build_service(svc, no_cache=no_cache)
            if rc == 0:
                exito = True
                ok.append(svc)
                print(f"[BUILD][OK] {svc} construido.")
                break
            print(f"[BUILD][WARN] {svc} falló (intento {intento + 1}/{BUILD_REINTENTOS + 1}, rc={rc}).")
            if intento < BUILD_REINTENTOS:
                time.sleep(5)  # respiro breve por si fue un corte de red transitorio
        if not exito:
            fallidos.append(svc)
            print(f"[BUILD][ERROR] {svc} falló tras {BUILD_REINTENTOS + 1} intentos. Se continúa con los demás.")

    return ok, fallidos


def rebuild_all():
    """
    Reconstruir TODO de forma INTELIGENTE, levantar y dejar el sistema listo.

    Flujo 100% automático (no pregunta nada):
      1. build secuencial por servicio con reintentos (ver _build_all_smart):
         si uno falla, NO reinicia el resto; reintenta solo el fallido (hasta
         BUILD_REINTENTOS veces) y continúa con los faltantes.
      2. Levantar servicios sin descargar modelos de IA.
    """
    ok, fallidos = _build_all_smart()

    print("\n" + "=" * 60)
    print("  RESUMEN DE BUILD")
    print("=" * 60)
    print(f"  OK ({len(ok)}): {', '.join(ok) or '—'}")
    print(f"  Fallidos ({len(fallidos)}): {', '.join(fallidos) or '—'}")

    if fallidos:
        print("\n[ADVERTENCIA] Algunos servicios no se construyeron. Se levantarán "
              "los que sí estén disponibles. Reintenta los fallidos con la opción 2.")

    # Levantar todo lo que haya quedado construido (no aborta si falta alguno).
    run("docker compose up --force-recreate -d", check=False)

    if fallidos:
        print(f"\n[OK PARCIAL] Stack levantado. Pendientes de build: {', '.join(fallidos)}.")
    else:
        print("\n[OK] Todo reconstruido y levantado. Sistema listo para usar.")


def rebuild_one():
    """Reconstruir un servicio especifico sin cache y recrearlo."""
    svc = elegir_servicio()
    run(f"docker compose build --no-cache {svc}")
    run(f"docker compose up --force-recreate --no-deps -d {svc}")
    print(f"\n[OK] {svc} reconstruido y levantado.")


def restart_all():
    """Reiniciar todos los servicios sin eliminar volumenes."""
    run("docker compose down")
    run("docker compose up -d")
    print("\n[OK] Todos los servicios reiniciados. Volumenes intactos.")


def restart_one():
    """Reiniciar un servicio especifico."""
    svc = elegir_servicio()
    run(f"docker compose restart {svc}")
    print(f"\n[OK] {svc} reiniciado.")


def status():
    """Ver estado de los servicios."""
    run("docker compose ps -a")


def logs():
    """Ver logs de un servicio."""
    svc = elegir_servicio()
    run(f"docker compose logs --tail=100 {svc}", check=False)


def stop_all():
    """Detener todos sin eliminar volumenes."""
    run("docker compose down")
    print("\n[OK] Servicios detenidos. Volumenes preservados.")


def start_all():
    """Levantar todos los servicios."""
    run("docker compose up -d")
    print("\n[OK] Servicios levantados.")


def reload_nginx():
    """
    Recrea SOLO nginx para aplicar cambios de rutas/proxy (frontend/default.conf)
    sin reconstruir ninguna imagen. Útil tras añadir/editar un location (ej. una
    API nueva): el config es un volumen montado, así que recrear el contenedor
    basta para que lo relea.
    """
    run("docker compose up -d --force-recreate nginx", check=False)
    print("\n[OK] nginx recreado. Cambios de rutas/proxy aplicados (sin rebuild).")


def configurar_ia():
    import webbrowser
    url = "http://localhost:5770/admin/settings/llm"
    print("Configura tu servidor Ollama o LM Studio en", url)
    webbrowser.open(url)


ACCIONES = {
    "1": rebuild_all,
    "2": rebuild_one,
    "3": restart_all,
    "4": restart_one,
    "5": status,
    "6": logs,
    "7": stop_all,
    "8": start_all,
    "9": configurar_ia,
    "10": reload_nginx,
}


def main():
    # Detecta GPU/CPU y fija COMPOSE_FILE para TODOS los `docker compose` siguientes.
    os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    if os.path.exists(".env.local"):
        os.environ.setdefault("COMPOSE_ENV_FILES", ".env.local")
    configurar_compose()

    # Permite ejecutar directamente con argumento: python coordinador.py 1
    if len(sys.argv) > 1:
        opcion = sys.argv[1]
        if opcion in ACCIONES:
            ACCIONES[opcion]()
            return
        print(f"[ERROR] Opcion invalida: {opcion}")
        sys.exit(1)

    # Modo interactivo
    while True:
        menu()
        opcion = input("Elige una opcion: ").strip()
        if opcion == "0":
            print("Adios!")
            break
        if opcion in ACCIONES:
            ACCIONES[opcion]()
            input("\nPresiona Enter para continuar...")
        else:
            print("[ERROR] Opcion invalida")


if __name__ == "__main__":
    main()
