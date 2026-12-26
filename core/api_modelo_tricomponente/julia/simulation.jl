# Fantomas de magnitud, tiempos en µs. La simulación es independiente del ajuste.
function phantom(te, v, hz, marrow=false)
    fat = v.S_bm * (marrow ? 6 : 1)
    [begin
        water = marrow ? fat * (0.15/0.85) * exp(-t/20000) :
            v.S_bw * exp(-t/v.T2_bw) + v.S_pw * exp(-t/v.T2_pw)
        abs(water + fat * exp(-t/v.T2_bm) * cispi(2hz*t/1e6))
    end for t in te]
end

function magnitude!(x, sigma, channels, seed)
    sigma >= 0 && 1 <= channels <= 256 && seed >= 0 || error("Ruido, canales o semilla inválidos")
    rng = Xoshiro(seed)
    z = similar(x)
    for j in 1:2channels
        randn!(rng,z)
        if j == 1
            @. x = (x + sigma*z)^2
        else
            @. x += (sigma*z)^2
        end
    end
    @. x = sqrt(x)
    x
end

function sim_table(y, sigma, channels, seed)
    bg = magnitude!(zeros(200_000),sigma,channels,seed)
    m = mean(bg)
    s = std(bg;corrected=false,mean=m)
    snr = @. 20 * log10(max(y,1e-12) / (s>0 ? s : 1e-12))
    (;y,noise_mean=m,noise_std=s,snr)
end

function simulate(q)
    mode = q.mode
    if mode == "summary"
        x = Vector{Float64}(q.values)
        m, med = mean(x), median(x)
        sd = length(x)>1 ? std(x) : 0.
        ref = q.reference
        if isnothing(ref) || iszero(ref)
            return (;m,med,sd,bias=nothing,robust=nothing,spread=nothing)
        end
        return (;m,med,sd,bias=(m-ref)/ref,robust=(med-ref)/ref,spread=sd/abs(ref))
    elseif mode == "draw"
        rng = isnothing(q.seed) ? Xoshiro() : Xoshiro(q.seed)
        name = rand(rng,sort!(collect(keys(q.options))))
        params = Dict{Symbol,Real}()
        for (key,(a,b)) in pairs(q.options[name])
            params[key] = a isa Integer && b isa Integer ? rand(rng,a:b) : a+(b-a)*rand(rng)
        end
        return (;name,params,seed=rand(rng,0:2147483646))
    elseif mode == "measure"
        return magnitude!(Vector{Float64}(q.y),q.sigma,q.channels,q.seed)
    elseif mode == "background"
        return magnitude!(zeros(q.n),q.sigma,q.channels,q.seed)
    elseif mode == "table"
        return sim_table(Vector{Float64}(q.y),q.sigma,q.channels,q.seed)
    end
    t = Vector{Float64}(q.te)
    mode == "mono" && return q.s0 .* exp.(-t ./ q.t2)
    mode == "ideal" && return phantom(t,q.base,q.hz)
    mode == "marrow" && return phantom(t,q.base,q.hz,true)
    mode == "series" && !isempty(t) || error("Escenario o TE inválido")
    p, id = q.params, q.id
    v = NamedTuple(q.base)
    if haskey(p,:t2_bw_us)
        bw=Float64(p.t2_bw_us)
        isfinite(bw) && bw>0 || error("T2* BW inválido")
        v=merge(v,(;T2_bw=bw))
    end
    extra = (;)
    if id == "S3_grasa_variable"
        f = clamp(Float64(p.fraccion_bm),0.,0.95)
        v = merge(v,(;S_bm=(v.S_bw+v.S_pw)*f/(1-f)))
        extra = (;fraccion_bm_verdadera=f)
    elseif id == "P1_sin_agua_ligada"
        v = merge(v,(;S_bw=0.))
    elseif id == "P4_componentes_juntos"
        v = merge(v,(;T2_pw=v.T2_bw*p.separacion))
        extra = (;separacion=p.separacion)
    end
    if id == "S2_mono_puro"
        s = Float64(get(p,:s0,1000.))
        nu = s .* exp.(-t ./ p.t2_us)
        truth = (;modelo="mono",T2=p.t2_us,S0=s)
    elseif id == "P2_serie_plana"
        nu = fill(Float64(p.nivel),length(t))
        truth = (;modelo="ninguno",T2=nothing,nota="No hay T2* verdadero: la señal no decae.")
    elseif id == "P6_ruido_puro"
        nu = zeros(length(t))
        truth = (;modelo="ninguno",T2=nothing,nota="Sin señal: cualquier T2* de aquí es ruido ajustado.")
    else
        nu = phantom(t,v,q.hz)
        if id == "P3_primer_eco_caido"
            nu[argmin(t)] *= p.atenuacion
            extra = (;atenuacion_primer_eco=p.atenuacion)
        elseif id == "P5_te_corrupto"
            i = min(Int(get(p,:indice,9))+1,length(t))
            original = t[i]
            t[i] *= p.factor
            extra = (;te_corrupto_us=t[i],te_correcto_us=original)
        elseif id == "P7_senal_aplanada"
            nu .*= range(1.,1/max(p.factor_escala,1e-6);length=length(t))
            extra = (;factor_escala=p.factor_escala,nota="El decaimiento viene aplanado: el R² no es interpretable.")
        end
        truth = (;modelo="tri",v...,extra...)
    end
    y = magnitude!(nu,q.sigma,q.channels,q.seed)
    marrow = q.marrow ? magnitude!(phantom(t,v,q.hz,true),q.sigma,q.channels,q.seed+1000) : nothing
    table = sim_table(y,q.sigma,q.channels,q.seed+1)
    (;te=t,marrow,truth,generator="Julia $(VERSION) Xoshiro v1",table...)
end
