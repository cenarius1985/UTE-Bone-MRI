"""
KomaApi — API REST (Genie.jl) que expone el motor de simulación/reconstrucción
de KomaMRI como un servicio de consumo dentro de la plataforma MRI-US.

Arranque:
    julia --project=. -e 'using KomaApi; KomaApi.start()'

Rutas (servidas internamente en :8003, publicadas por nginx bajo /api/koma/):
    GET  /health
    GET  /sequences
    GET  /phantoms
    POST /simulate
    POST /reconstruct
    GET  /jobs
    GET  /jobs/:id
"""
module KomaApi

using Genie
using Genie.Router
using Genie.Renderer.Json
using Genie.Requests
using HTTP

# Submódulos internos (orden de inclusión importa por las dependencias)
include("config.jl");   using .Config
include("storage.jl");  using .Storage
include("koma.jl");     using .Koma
include("mrireco.jl");  using .MRIrecoCore
include("uteseq.jl");   using .UTESeq
include("handlers.jl"); using .Handlers

function setup_routes()
    route("/health") do
        json(Handlers.health())
    end

    route("/sequences") do
        json(Handlers.list_sequences())
    end

    # FASE C — figuras Plotly de una secuencia (JSON crudo, sin doble-encoding)
    route("/sequences/plots", method = POST) do
        body = Handlers.sequence_plots(jsonpayload())
        HTTP.Response(200, ["Content-Type" => "application/json"]; body = body)
    end

    # FASE D — log incremental para seguimiento casi en tiempo real
    route("/jobs/log", method = POST) do
        json(Handlers.job_log(jsonpayload()))
    end

    route("/phantoms") do
        json(Handlers.list_phantoms())
    end

    # FASE E — scanner por defecto (Scanner() de KomaMRI)
    route("/scanner/default") do
        json(Handlers.scanner_default())
    end

    # FASE E — preview de mapa de fantoma (figura Plotly cruda)
    route("/phantoms/preview", method = POST) do
        body = Handlers.phantom_preview(jsonpayload())
        HTTP.Response(200, ["Content-Type" => "application/json"]; body = body)
    end

    # FASE E — subida de .seq (multipart)
    route("/sequences/upload", method = POST) do
        json(Handlers.upload_sequence(filespayload()))
    end

    # FASE E — subida de fantoma JEMRIS .h5 (multipart)
    route("/phantoms/upload", method = POST) do
        json(Handlers.upload_phantom(filespayload()))
    end

    route("/simulate", method = POST) do
        json(Handlers.run_simulation(jsonpayload()))
    end

    route("/reconstruct", method = POST) do
        json(Handlers.run_reconstruction(jsonpayload()))
    end

    # Core MRIReco.jl — reconstrucción cartesiana desde staging compartido
    # con reconstruction-api (algoritmo `mrireco` del tipo cartesiana).
    route("/mrireco/reconstruct", method = POST) do
        json(Handlers.run_mrireco(jsonpayload()))
    end

    # PRD 16 — generación de la secuencia UTE-2D en Julia/KomaMRI con ramp
    # sampling REAL (ADC multi-evento). Síncrono; escribe al staging compartido
    # con sequence-api, que lo publica bajo resultados/secuencias/.
    route("/seq/ute", method = POST) do
        json(Handlers.generate_ute_sequence(jsonpayload()))
    end

    route("/seq/epi-blipped", method = POST) do
        json(Handlers.generate_epi_sequence(jsonpayload()))
    end
    route("/seq/epi-blipped/check", method = POST) do
        json(Handlers.check_epi_sequence(jsonpayload()))
    end

    route("/jobs") do
        json(Handlers.list_jobs())
    end

    route("/jobs/:id") do
        json(Handlers.get_job(params(:id)))
    end
end

"Arranca el servidor Genie en primer plano (bloqueante, apto para Docker)."
function start()
    @info "Iniciando KomaApi" host = Config.API_HOST port = Config.API_PORT gpu = Koma.gpu_available()
    setup_routes()

    Genie.config.server_host   = Config.API_HOST
    Genie.config.server_port   = Config.API_PORT
    Genie.config.run_as_server = true

    up(Config.API_PORT, Config.API_HOST; async = false)

    # Red de seguridad: si up() retorna, mantener el proceso vivo.
    while true
        sleep(3600)
    end
end

end
