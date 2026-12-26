# Requiere PowerShell 7, Python, Compose GPU activo y el SQLite del estudio.
$ErrorActionPreference = 'Stop'
Push-Location (Join-Path $PSScriptRoot '..')
try {
$destino = Join-Path ([IO.Path]::GetTempPath()) ("mri-qa-" + (Get-Date -Format 'yyyyMMdd-HHmmss'))
New-Item -ItemType Directory -Path $destino | Out-Null
Write-Output $destino
julia --startup-file=no core/api_mapas_t2/tests-code/test_dixon.jl
if ($LASTEXITCODE) {throw 'Error en pruebas de Julia'}
$ids = python -c "import sqlite3,json;print(json.dumps([a[0] for a in sqlite3.connect('file:../Proyecto-Tesis/RESULTADOS-MAPAS-T2/database/mapas_t2.sqlite3?mode=ro',uri=True).execute('select wf_separation_ref from mapas where serie=? order by id_sujeto',('Water',))]))"
if ($LASTEXITCODE -or ($ids | ConvertFrom-Json).Count -ne 22) {throw 'Se esperaban 22 estudios vigentes'}
$ids | docker run --rm -i --gpus all --volumes-from mapas-t2-api-diia:ro -v "${PWD}/core/api_mapas_t2:/app:ro" -v "${PWD}/scripts/bench_wf.py:/bench.py:ro" -e PYTHONDONTWRITEBYTECODE=1 -e PYTHONPATH=/app -e MAPAS_T2_DIR=/mapas_t2_analysis -e JULIA_BACKEND=cuda -e JULIA_DEPOT_PATH=/root/.julia:/cache: -e NUMBA_NUM_THREADS=4 proyecto-informatico-mri-us-dockerizado-mapas-t2-api python -u /bench.py hmrgc_python julia_cpu julia_cuda | Where-Object { $_ -match '^\{' } | Set-Content (Join-Path $destino 'wf.jsonl')
if ($LASTEXITCODE) {throw 'Error en motores WF'}
$rows = Get-Content (Join-Path $destino 'wf.jsonl') | ConvertFrom-Json
if ($rows.Count -ne 66 -or ($rows | Where-Object { $_.error })) {throw 'Benchmark incompleto'}
foreach ($row in $rows) {
    if ($row.engine -eq 'julia_cuda' -and ($row.max_cpu_gpu.PSObject.Properties.Value | Where-Object { $_ -gt 0 })) {
        throw 'Dixon CPU y GPU difieren'
    }
}
docker cp scripts/bench_roi.py mapas-t2-api-diia:/tmp/bench_roi.py
$ids| docker exec -i -e PYTHONPATH=/app mapas-t2-api-diia python -B -u /tmp/bench_roi.py | Set-Content (Join-Path $destino 'roi.jsonl')
if ($LASTEXITCODE) {throw 'Error en ROI'}
$curvas = Get-Content (Join-Path $destino 'roi.jsonl') | ConvertFrom-Json
if ($curvas.Count -ne 22 -or ($curvas | Where-Object {
    $_.max_abs_t2_us -gt 0.05 -or $_.max_abs_fractions -gt 0.00001 -or $_.cpu_converged -ne $_.cuda_converged
})) {throw 'Revisar la paridad de los ajustes por ROI'}
$ids = @'
import sqlite3,json,statistics
c=sqlite3.connect('file:../Proyecto-Tesis/RESULTADOS-MAPAS-T2/database/mapas_t2.sqlite3?mode=ro',uri=True)
d={}
for w,s in c.execute("select wf_separation_ref,id_sujeto from mapas where serie='Water' order by id_sujeto"):
 a=[v for v, in c.execute("""select ct_po_pct from us_bdat_mediciones join us_bdat_enlaces using(archivo) where estado_enlace='cohorte' and id_sujeto=? and corrida_id=(select corrida_id from us_bdat_corridas order by creado_utc desc limit 1) and ct_po_pct is not null""",(s,))]
 d[w]=statistics.median(a) if a else None
print(json.dumps(d))
'@|python -
$ids | docker run --rm -i --gpus all --volumes-from mapas-t2-api-diia:ro -v "${PWD}/core/api_mapas_t2:/app:ro" -v "${PWD}/scripts/qa_mri.py:/bench.py:ro" -e ALIGN_BACKEND=cpu -e MRI_SHARED_SRC=/opt/MRIProcessing/src -e PYTHONDONTWRITEBYTECODE=1 -e PYTHONPATH=/app -e MAPAS_T2_DIR=/mapas_t2_analysis -e JULIA_BACKEND=cuda -e JULIA_DEPOT_PATH=/root/.julia:/cache: -e NUMBA_NUM_THREADS=4 proyecto-informatico-mri-us-dockerizado-mapas-t2-api python -u /bench.py
if ($LASTEXITCODE) {throw 'Error de paridad'}
Get-Content scripts/bench_batch.py -Raw|docker run --rm -i --gpus all --volumes-from tricomponent-api-diia:ro -v "${PWD}/core/api_modelo_tricomponente:/app:ro" -e T2_TIMEOUT_SECONDS=600 -e T2_BATCH_CUDA=1 -e JULIA_DEPOT_PATH=/root/.julia:/cache: -e JULIA_NUM_THREADS=4 -e PYTHONDONTWRITEBYTECODE=1 -e PYTHONPATH=/app:/app/src proyecto-informatico-mri-us-dockerizado-tricomponent-api python -u -
if ($LASTEXITCODE) {throw 'Error en banco tricomponente'}
docker cp core/api_koma/tests-code/test_uteseq.jl koma-api-diia:/tmp/test_ute_integral.jl
docker exec -e UTESEQ_TEST_NX500=1 koma-api-diia julia --project=/app /tmp/test_ute_integral.jl
if ($LASTEXITCODE) {throw 'Error UTE'}
} finally {
    Pop-Location
}
