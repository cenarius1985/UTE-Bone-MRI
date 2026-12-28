using Test, KomaMRI, HDF5, JSON3
ENV["KOMA_RESULTS_DIR"] = mktempdir()
include(joinpath(@__DIR__, "..", "src", "KomaApi.jl"))
const EPI = KomaApi.Koma.EPISeq
const H = KomaApi.Handlers

@testset "EPI Blipped" begin
    name, preview = KomaApi.Koma.load_sequence(Dict("source"=>"epi_blipped"),"")
    @test name == "epi_blipped"
    @test preview.DEF["Ny"] == 32
    @test preview.DEF["B0"] ≈ 0.55
    @test length(preview.EXT[1]) == 1
    for opts in (Dict("Ny"=>3), Dict("Nx"=>0), Dict("fov"=>NaN),
                 Dict("Ny"=>true), Dict("nx"=>128), Dict("roDuration"=>0.0004))
        @test_throws ArgumentError EPI.build_epi(opts)
    end
    nope = EPI.build_epi(merge(EPI.PREVIEW,Dict{String,Any}("pe_enable"=>false)))
    @test maximum(abs,get_kspace(nope)[2][:,2]) < 1e-5
    @test H.generate_epi_sequence(Dict("Ny"=>4))["error"] == "epi_invalid_request"
    @test H.generate_epi_sequence(Dict("params"=>Dict("Ny"=>3)))["field"] == "Ny"

    opts = Dict("Ny"=>8,"nSlices"=>2,"nRepetitions"=>2)
    meta = H.generate_epi_sequence(Dict("params"=>opts))
    @test meta["timing_ok"] && meta["hardware_ok"]
    file(key) = joinpath(KomaApi.Config.RESULTS_DIR,split(meta[key],"/")[4:end]...)
    seq = read_seq(file("seq_url"))
    @test get_adc_sampling_times(seq) ≈ get_adc_sampling_times(EPI.build_epi(opts)) atol=1e-9
    n = meta["adc_samples"]
    @test n == 504
    @test length(seq) == 48
    @test seq.RF[1,1].Δf ≈ -seq.RF[1,13].Δf
    @test seq.RF[1,1].Δf ≈ seq.RF[1,25].Δf
    @test length(seq.EXT[1]) == 1
    @test JSON3.read(read(file("metadata_url"),String)).params.Ny == 8
    k = get_kspace(seq)[2]
    for i in 4:11
        g, a = seq.GR[1,i], seq.ADC[i]
        dwell = a.T/(a.N-1)
        @test a.delay - dwell/2 ≈ g.rise
        @test a.delay + a.T + dwell/2 ≈ g.rise + g.T
    end
    @test maximum(abs,k[:,3]) < 1e-4
    @test k[1:n,1] ≈ ((0:n-1) .+ 0.5 .- n/2) .* (500/n) atol=1e-5
    @test maximum(abs,diff(reshape(k[:,2],n,:),dims=1)) < 1e-8
    @test k[1:n,1] ≈ reverse(k[n+1:2n,1]) atol=1e-4
    @test k[1:n:8n,2] ≈ collect(3:-1:-4)./0.256 atol=1e-4
    h5open(file("trajectory_url"),"r") do h
        @test read(h["ktraj_adc_x"]) ≈ 2π .* k[:,1] atol=1e-3
        @test read(h["ktraj_adc_y"]) ≈ 2π .* k[:,2] atol=1e-3
        t = read(h["t_adc"])
        ex = read(h["t_excitation"])
        @test length(t)==32n
        @test 1000*(ex[3]-ex[1]) ≈ meta["TR_ms"]
        @test 1000*((t[4n-n÷2]+t[4n-n÷2+1])/2-ex[1]) ≈ meta["TE_ms"] atol=0.001
    end
    mktempdir() do dir
        full = EPI.generate_epi(Dict(),dir)
        @test full["TR_ms"] ≈ 7548.8
        @test full["TE_ms"] ≈ 376.48
        h5open(joinpath(dir,"ktraj.h5"),"r") do h
            @test length(h["t_adc"]) == 504*392*10*4
            @test length(h["t_excitation"]) == 40
        end
    end
end

@testset "EPI Blipped | Bloch CPU" begin
    seq = EPI.build_epi(Dict("nRepetitions"=>1))
    z = collect(-4.5:4.5).*0.0035
    obj = Phantom(x=zeros(10),y=zeros(10),z=z,T1=fill(1.,10),T2=fill(0.1,10))
    signal = vec(simulate(obj,seq,EPI.SYS;sim_params=Dict{String,Any}(
        "gpu"=>false,"return_type"=>"mat","Nblocks"=>100)))
    @test length(signal) == 10*392*504
    @test all(isfinite,signal)
    @test all(maximum(abs,shot)>0 for shot in eachcol(reshape(signal,:,10)))
end

@testset "EPI STIR" begin
    base = EPI.build_epi(EPI.PREVIEW)
    opts = merge(EPI.PREVIEW,Dict("TI_ms"=>139))
    stir = EPI.build_epi(opts)
    @test_throws ArgumentError EPI.build_epi(Dict("TI_ms"=>1))
    @test stir.DEF["TeEffective_ms"] ≈ base.DEF["TeEffective_ms"]
    @test stir.DEF["TrEffective_ms"] > base.DEF["TrEffective_ms"]
    @test get_kspace(stir)[2] ≈ get_kspace(base)[2] atol=1e-4
    mktempdir() do dir
        params = Dict("Ny"=>8,"nSlices"=>10,"nRepetitions"=>2,"TI_ms"=>139)
        meta = EPI.generate_epi(params,dir)
        @test meta["TI_ms"] == 139
        seq = read_seq(joinpath(dir,"epi_blipped.seq"))
        starts = KomaMRI.get_block_start_times(seq)
        center(i) = starts[i]+seq.RF[1,i].delay+seq.RF[1,i].center
        for i in 1:14:length(seq)
            @test seq.RF[1,i].use isa Inversion
            @test seq.RF[1,i+2].use isa Excitation
            @test center(i+2)-center(i) ≈ 0.139 atol=1e-8
            @test seq.RF[1,i].Δf/seq.GR[3,i].A ≈ seq.RF[1,i+2].Δf/seq.GR[3,i+2].A rtol=1e-5
        end
        h5open(joinpath(dir,"ktraj.h5"),"r") do h
            @test read(h["t_inversion"]) ≈ center.(1:14:length(seq))
            @test read(h["t_excitation"]) ≈ center.(3:14:length(seq))
        end
    end
    function peak(s,t1,hz)
        obj = Phantom(x=[0.],T1=[t1],T2=[0.1],Δw=[2π*hz])
        maximum(abs,simulate(obj,s,EPI.SYS;sim_params=Dict{String,Any}(
            "gpu"=>false,"return_type"=>"mat","Nblocks"=>1)))
    end
    @test peak(stir,0.2,-80.) < 0.1peak(base,0.2,-80.)
    @test peak(stir,1.,0.) > 0.65peak(base,1.,0.)
end

@testset "EPI timing and slew" begin
    opts = Dict("Ny"=>8,"nSlices"=>2,"nRepetitions"=>2,"TI_ms"=>139,"TE_ms"=>40,"TR_ms"=>600)
    m = H.check_epi_sequence(opts)
    @test m.TE_ms ≈ 40
    @test m.TR_ms ≈ 600
    @test m.minTE_ms < 40 && m.minTR_ms < 600
    @test all(0 .< m.slew .<= m.limit+1e-8)
    @test m.slew[1] ≈ 30
    @test m.slew[3] ≈ 4/(.003*.003*γ*350e-6)
    @test_throws ArgumentError EPI.build_epi(merge(opts,Dict("TE_ms"=>1)))
    @test_throws ArgumentError EPI.build_epi(merge(opts,Dict("TR_ms"=>1)))
    @test H.check_epi_sequence(merge(opts,Dict("TE_ms"=>1))).TE_ms ≈ m.minTE_ms
    mktempdir() do dir
        EPI.generate_epi(opts,dir)
        q=read_seq(joinpath(dir,"epi_blipped.seq"))
        t=get_adc_sampling_times(q)
        n=q.ADC[6].N
        centers=KomaMRI.get_block_start_times(q)[3:14:length(q)] .+ q.RF[1,3].delay .+ q.RF[1,3].center
        @test centers[3]-centers[1] ≈ .600
        for j in 0:3
            i=j*8n+4n-n÷2
            @test (t[i]+t[i+1])/2-centers[j+1] ≈ .040 atol=1e-8
        end
    end
end

@testset "EPI slew budget" begin
    base = EPI.diagnostics(EPI.build_epi())
    @test base.readout_slew ≈ 29.12525 atol=1e-4
    @test_throws ArgumentError EPI.build_epi(Dict("maxSlew"=>31))
    for limit in (25,20,15,10)
        seq = EPI.build_epi(Dict("maxSlew"=>limit,"TI_ms"=>139))
        d = EPI.diagnostics(seq)
        @test d.limit == limit
        @test maximum(d.slew) <= limit+1e-8
        @test d.readout_slew <= limit+1e-8
        @test d.minTE_ms > base.minTE_ms
        @test d.samples == base.samples
    end
end

@testset "Partial Fourier ky" begin
    for pf in (5,6,7,8)
        s = EPI.build_epi(merge(EPI.PREVIEW,Dict("pfEighths"=>pf)))
        k = get_kspace(s)[2]
        rows = 4pf
        n = s.DEF["ADCSamples"]
        @test s.DEF["AcquiredLines"]==rows
        @test k[1:n:end,2] ≈ collect(rows-17:-1:-16)./0.256 atol=1e-6
        @test length(s)==rows+4
        @test s.DEF["TeEffective_ms"] <= EPI.build_epi(EPI.PREVIEW).DEF["TeEffective_ms"]
    end
    @test_throws ArgumentError EPI.build_epi(Dict("pfEighths"=>4))
end
