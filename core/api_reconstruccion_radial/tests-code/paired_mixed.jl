# Benchmark only. M2 uses the identity temporal basis, so every echo
# may have its own normal operator while sharing first-echo sensitivities.
function mixed_m2(q)
    cfg=q.params
    n=Int(cfg.im_size)
    nt=length(q.files)
    cs=npzread(joinpath(q.dir,"cs.npy"))
    shifts=zeros(2,nt)
    phases=zeros(nt)
    X=zeros(C32,nt,n,n)
    iterations=Int[]
    residuals=Float64[]
    s=nothing
    samples=Int[]
    errors=Float64[]
    patch(a,b)=round(Int,a*n/256):round(Int,b*n/256)
    elapsed=@elapsed for (j,path) in enumerate(q.files)
        if j>1
            shifts[:,j]=first(ecc(cs[1,:,:],cs[j,:,:]))
        end
        nodes=permutedims(Float32.(npzread(q.trajectories[j])))
        g=plan_for(copy(nodes),Int(q.channels),n,cfg,true)
        push!(samples,size(nodes,2))
        push!(errors,g.err)
        raw=permutedims(npzread(path),(1,3,2))
        @assert all(isfinite,raw) && size(raw,1)*size(raw,2)==samples[end]
        if j==1
            _,s,_=prepare(raw,g,n,Int(cfg.walsh_steps))
        end
        ramp=CuArray(C32.(cispi.(-2 .* (nodes'*shifts[:,j]))))
        b=encode(raw,g,s,ramp)
        if cfg.joint_phase==1
            phases[j]=angle(sum(b[patch(151,163),patch(124,142)]))
        end
        rhs=reshape(C32.(vec(b).*cis(-phases[j])),1,:)
        image,_,it,res=solve_maps(g,s,rhs,ones(ComplexF64,1,1),true,cfg)
        X[j,:,:].=reshape(image,n,n)
        append!(iterations,it)
        append!(residuals,res)
    end
    @assert all(isfinite,X) && all(isfinite,residuals)
    npzwrite(joinpath(q.dir,"m2.npy"),X)
    info=Dict("m2"=>(;method="M2",iterations=sum(iterations),iterations_per_map=iterations,
        residuals,seconds=elapsed/nt,processing_time_s=elapsed/nt,solve_seconds=elapsed,
        rank=nt,family="identity",registered=true,scale=1,toeplitz=true,
        normal_error=maximum(errors),tikhonov_param=cfg.tikhonov_param))
    (;info,operator=operator_name(cfg),channels=q.channels,samples,
      shifts=[shifts[:,j] for j=1:nt],phases)
end
