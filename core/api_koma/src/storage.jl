"""
Gestión de salidas en disco, ordenadas por fecha, replicando la convención
del resto de módulos de la plataforma:

    RESULTS_DIR / YYYY-MM-DD / HHMMSS_<nombre> / { metadata.json, console.log, ... }

El `job_id` tiene el formato `YYYYMMDD_HHMMSS_<6hex>` (igual que los módulos
Python del proyecto).
"""
module Storage

using Dates, Random, JSON3

export new_job_dir, write_metadata

"""
Crea el directorio de salida de un job y devuelve una named tuple con
`dir` (ruta absoluta), `date` ("YYYY-MM-DD") y `folder` ("HHMMSS_<nombre>").

`now()` usa la zona horaria del contenedor (TZ=America/Santiago).
"""
function new_job_dir(results_dir::AbstractString, name::AbstractString)
    n = now()
    date   = Dates.format(n, "yyyy-mm-dd")
    tstamp = Dates.format(n, "HHMMSS")

    safe = replace(strip(String(name)), r"[^A-Za-z0-9_\-]+" => "_")
    isempty(safe) && (safe = "job")

    folder = "$(tstamp)_$(safe)"
    dir = joinpath(results_dir, date, folder)
    mkpath(dir)
    return (dir = dir, date = date, folder = folder)
end

"Construye el job_id determinista a partir de la fecha y la carpeta."
job_id_from(date::AbstractString, folder::AbstractString) =
    "$(replace(date, "-" => ""))_$(folder)"

"Escribe metadata.json con indentación legible."
function write_metadata(dir::AbstractString, meta)
    open(joinpath(dir, "metadata.json"), "w") do io
        JSON3.pretty(io, meta)
    end
end

end
