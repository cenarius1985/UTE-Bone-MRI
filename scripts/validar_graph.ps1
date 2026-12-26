# PowerShell 7, Compose GPU y la base activa del estudio en modo lectura.
$ErrorActionPreference = 'Stop'
Push-Location (Join-Path $PSScriptRoot '..')
try {
    $out = Join-Path ([IO.Path]::GetTempPath()) ("mri-graph-" + (Get-Date -Format 'yyyyMMdd-HHmmss'))
    New-Item -ItemType Directory -Path $out | Out-Null
    Write-Output $out
    julia --startup-file=no core/api_mapas_t2/tests-code/test_graph.jl
    if ($LASTEXITCODE) {throw "Corte o fiabilidad incorrectos"}
$ids = python -c "import sqlite3,json;print(json.dumps([a[0] for a in sqlite3.connect('file:../Proyecto-Tesis/RESULTADOS-MAPAS-T2/database/mapas_t2.sqlite3?mode=ro',uri=True).execute('select wf_separation_ref from mapas where serie=? order by id_sujeto',('Water',))]))"
$ids | docker run --rm -i --gpus all --volumes-from mapas-t2-api-diia:ro -v "${PWD}/core/api_mapas_t2:/app:ro" -v "${PWD}/scripts/bench_wf.py:/bench.py:ro" -e PYTHONDONTWRITEBYTECODE=1 -e PYTHONPATH=/app -e MAPAS_T2_DIR=/mapas_t2_analysis -e JULIA_BACKEND=cuda -e JULIA_DEPOT_PATH=/root/.julia:/cache: -e NUMBA_NUM_THREADS=4 proyecto-informatico-mri-us-dockerizado-mapas-t2-api python -u /bench.py hmrgc_python julia_cpu julia_cuda | Set-Content (Join-Path $out 'multires.jsonl')
if ($LASTEXITCODE) {throw "Error en multires"}
$ids = python -c "import sqlite3,json;print(json.dumps([a[0] for a in sqlite3.connect('file:../Proyecto-Tesis/RESULTADOS-MAPAS-T2/database/mapas_t2.sqlite3?mode=ro',uri=True).execute('select wf_separation_ref from mapas where serie=? order by id_sujeto',('Water',))]))"
$ids | docker run --rm -i --gpus all --volumes-from mapas-t2-api-diia:ro -v "${PWD}/core/api_mapas_t2:/app:ro" -v "${PWD}/scripts/ablation_graph.py:/bench.py:ro" -e PYTHONDONTWRITEBYTECODE=1 -e PYTHONPATH=/app -e MAPAS_T2_DIR=/mapas_t2_analysis -e JULIA_BACKEND=cpu -e JULIA_DEPOT_PATH=/root/.julia:/cache: -e NUMBA_NUM_THREADS=4 proyecto-informatico-mri-us-dockerizado-mapas-t2-api python -u /bench.py  | Set-Content (Join-Path $out 'graph_ablation.jsonl')
if ($LASTEXITCODE) {throw "Error en graph_ablation"}
$ids = python -c "import sqlite3,json;print(json.dumps([a[0] for a in sqlite3.connect('file:../Proyecto-Tesis/RESULTADOS-MAPAS-T2/database/mapas_t2.sqlite3?mode=ro',uri=True).execute('select wf_separation_ref from mapas where serie=? order by id_sujeto',('Water',))]))"
docker cp scripts/graph_paired.py mapas-t2-api-diia:/tmp/graph_paired.py
$ids| docker exec -i -e PYTHONPATH=/app mapas-t2-api-diia python -B -u /tmp/graph_paired.py | Set-Content (Join-Path $out 'graph_paired.jsonl')
if ($LASTEXITCODE) {throw "Error en graph_paired"}
$ids = python -c "import sqlite3,json;print(json.dumps(sqlite3.connect('file:../Proyecto-Tesis/RESULTADOS-MAPAS-T2/database/mapas_t2.sqlite3?mode=ro',uri=True).execute('select w.wf_separation_ref,w.t2_map_id,f.t2_map_id from mapas w join mapas f using(id_sujeto) where w.serie=? and f.serie=? order by w.id_sujeto',('Water','Fat')).fetchall()))"
$ids | docker run --rm -i --gpus all --volumes-from mapas-t2-api-diia:ro -v "${PWD}/core/api_mapas_t2:/app:ro" -v "${PWD}/scripts/replay_multires.py:/bench.py:ro" -e PYTHONDONTWRITEBYTECODE=1 -e PYTHONPATH=/app -e MAPAS_T2_DIR=/mapas_t2_analysis -e JULIA_BACKEND=cuda -e JULIA_DEPOT_PATH=/root/.julia:/cache: -e MRI_SHARED_SRC=/opt/MRIProcessing/src -e NUMBA_NUM_THREADS=4 proyecto-informatico-mri-us-dockerizado-mapas-t2-api python -u /bench.py  | Set-Content (Join-Path $out 'parity_multires.jsonl')
if ($LASTEXITCODE) {throw "Error en parity_multires"}
$ids = python -c "import sqlite3,json;print(json.dumps(sqlite3.connect('file:../Proyecto-Tesis/RESULTADOS-MAPAS-T2/database/mapas_t2.sqlite3?mode=ro',uri=True).execute('select w.wf_separation_ref,w.t2_map_id,f.t2_map_id from mapas w join mapas f using(id_sujeto) where w.serie=? and f.serie=? order by w.id_sujeto',('Water','Fat')).fetchall()))"
$ids | docker run --rm -i --volumes-from mapas-t2-api-diia:ro -v "${PWD}/core/api_mapas_t2:/app:ro" -v "${PWD}/scripts/replay_multires.py:/bench.py:ro" -e PYTHONDONTWRITEBYTECODE=1 -e PYTHONPATH=/app -e MAPAS_T2_DIR=/mapas_t2_analysis -e JULIA_BACKEND=cpu -e JULIA_DEPOT_PATH=/root/.julia:/cache: -e MRI_SHARED_SRC=/opt/MRIProcessing/src -e NUMBA_NUM_THREADS=4 proyecto-informatico-mri-us-dockerizado-mapas-t2-api python -u /bench.py --cpu-only  | Set-Content (Join-Path $out 'parity_cpu.jsonl')
if ($LASTEXITCODE) {throw "Error en parity_cpu"}
docker cp scripts/replay_quality.py tricomponent-api-diia:/tmp/replay_quality.py
Get-Content resultados/validacion_ute/TE_20261225/ajustes.csv |docker exec -i -e PYTHONPATH=/app:/app/src tricomponent-api-diia python -B -u /tmp/replay_quality.py | Set-Content (Join-Path $out 'quality_final.jsonl')
if ($LASTEXITCODE) {throw "Error en quality_final"}
    $r=Get-Content (Join-Path $out 'multires.jsonl')|ConvertFrom-Json
    if ($r.Count -ne 66 -or ($r|Where-Object {$_.error -or ($_.engine -ne 'hmrgc_python' -and ($_.exact -contains $false -or $_.layers.Count -ne 3))})) {throw 'Error de equivalencia en el grafo'}
    $r=Get-Content (Join-Path $out 'graph_paired.jsonl')|ConvertFrom-Json
    if ($r.Count -ne 44 -or ($r|Where-Object {-not $_.finite_equal -or -not $_.qc_equal -or -not $_.complex_exact -or $_.max_pi_pp -gt 0 -or $_.max_t2_us -gt 0.05})) {throw 'Error de equivalencia entre dispositivos'}
    foreach($name in 'parity_cpu','parity_multires'){
        $r=Get-Content (Join-Path $out "$name.jsonl")|ConvertFrom-Json
        $n=if($name -eq 'parity_cpu'){88}else{132}
        if($r.Count -ne $n -or ($r|Where-Object {-not $_.current_exact -or -not $_.mask_equal})){throw "Error de paridad en $name"}
    }
} finally {
    Pop-Location
}