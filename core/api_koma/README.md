# API KomaMRI (`koma-api`)

API REST en **Julia + Genie.jl** que expone el motor de **KomaMRI** (simulación de
Bloch + reconstrucción) como un servicio de consumo de la plataforma MRI-US.

- Puerto interno: **8007** · Ruta pública (nginx): **`/api/koma/`**
- GPU opcional vía **CUDA.jl** (fallback CPU automático)
- Salidas por fecha en `resultados/koma/YYYY-MM-DD/HHMMSS_<nombre>/`

## Estructura

```
core/api_koma/
├── Project.toml          # deps Julia (KomaMRI, CUDA, Genie, JSON3, MAT, PNGFiles)
├── Dockerfile
└── src/
    ├── KomaApi.jl        # módulo raíz: rutas Genie + arranque del servidor
    ├── config.jl         # configuración por ENV
    ├── storage.jl        # carpeta de salida por fecha + metadata.json
    ├── koma.jl           # envoltura de KomaMRI (simulate / reconstruction)
    └── handlers.jl       # lógica de cada endpoint
```

## Endpoints

| Método | Ruta (pública) | Descripción |
|--------|----------------|-------------|
| GET  | `/api/koma/health` | Estado + `gpu_available` + versión |
| GET  | `/api/koma/sequences` | Lista `.seq` en el volumen `./secuencias` |
| GET  | `/api/koma/phantoms` | Fantomas disponibles (`brain2D`, `brain3D`, `pelvis2D`, `brainUTE2D`) |
| POST | `/api/koma/simulate` | Lanza simulación (+ reconstrucción si `auto_reconstruct`) |
| POST | `/api/koma/reconstruct` | Reconstruye un job (señal cruda en memoria) |
| GET  | `/api/koma/jobs` | Lista jobs (escaneo de `resultados/koma/`) |
| GET  | `/api/koma/jobs/{id}` | Detalle de un job |

### Ejemplo `POST /api/koma/simulate`

```bash
# Simulación rápida con la secuencia EPI de ejemplo + fantoma de cerebro 2D
curl -X POST http://localhost:5770/api/koma/simulate \
  -H 'Content-Type: application/json' \
  -d '{"name":"demo","sequence":{"source":"default"},"phantom":{"type":"brain2D"},"sim_params":{"gpu":false},"auto_reconstruct":true}'
```

```bash
# Usando una .seq generada por el módulo de secuencias UTE
curl -X POST http://localhost:5770/api/koma/simulate \
  -H 'Content-Type: application/json' \
  -d '{"name":"ute_test","sequence":{"source":"secuencias","path":"2026-05-31/120000_x/UTE.seq"},"phantom":{"type":"brain2D"}}'
```

```bash
# Fantoma de cerebro adaptado para UTE (.h5 predefinido en ./core/api_koma/phantoms,
# montado read-only en /phantoms). Recomendado con secuencias UTE (T2* corto).
curl -X POST http://localhost:5770/api/koma/simulate \
  -H 'Content-Type: application/json' \
  -d '{"name":"ute_brain","sequence":{"source":"secuencias","path":"2026-05-31/120000_x/UTE.seq"},"phantom":{"type":"brainUTE2D"}}'
```

Respuesta (resumen):
```json
{
  "job_id": "20260531_143025_demo",
  "status": "completed",
  "gpu_used": false,
  "elapsed_s": 12.3,
  "output_dir": "/resultados/koma/2026-05-31/143025_demo",
  "files": ["signal.mat", "image.mat", "image_magnitude.png"],
  "recon": { "done": true, "reconSize": [101, 101] }
}
```

La imagen reconstruida queda accesible en:
`http://localhost:5770/resultados/koma/2026-05-31/143025_demo/image_magnitude.png`

## Desarrollo local (sin Docker)

```bash
cd core/api_koma
julia --project=. -e 'using Pkg; Pkg.instantiate()'
KOMA_RESULTS_DIR=./_out KOMA_SEQUENCES_DIR=./_seq \
  julia --project=. -e 'using KomaApi; KomaApi.start()'
```

## Notas

- **TTFX**: la primera simulación tras arrancar tarda más (compilación JIT de Julia).
  El `Dockerfile` precompila para mitigarlo; el healthcheck usa `start_period: 180s`.
- **GPU**: requiere NVIDIA + NVIDIA Container Toolkit. Sin GPU corre en CPU.
- **Concurrencia**: un solo proceso Julia; los jobs se serializan.
- **`/reconstruct`** usa una caché en memoria de la señal cruda; se pierde al
  reiniciar el contenedor (re-ejecutar `/simulate` en ese caso).
