# Adaptado de RESULTADOS-RECO-UTE/src/{basis,fit,fisher_basis,ecc,joint,cohort_gpu}.jl
using LinearAlgebra, Random, Statistics
const TE=[30,60,100,200,500,1000,2500,4000,8000,12200,20000,25000]
const ts=TE./1000

function synth(ts,rng,n; mismatch=false)
    a=0.01 .+ rand(rng,3,n)
    a ./= sum(a,dims=1)
    tau= [0.2,6.,9.] .+ [1.,24.,23.] .* rand(rng,3,n)
    hz=76 .+ 12rand(rng,n)
    if mismatch
        tau[1,:] .+= 1.2
        hz .+= 22
    end
    D=[a[1,j]*exp(-t/tau[1,j])+a[2,j]*exp(-t/tau[2,j])+a[3,j]*exp(-t/tau[3,j])*cispi(2hz[j]*t/1000) for t in ts,j in 1:n]
    D,vcat(tau,a,hz')
end
function basis(D,w)
    s=sqrt.(w)
    f=svd(s.*D)
    # Recover original coordinates and orthonormalize without changing the nested spans.
    Matrix(qr(f.U./s).Q), f.S
end
# Exploratory constrained least-squares on magnitude. Parameters in ms.
function model(z,hz)
    tau=exp.(z[1:3])
    a=z[4:6]
    E=complex.(exp.(-ts./tau'))
    E[:,3].*=cispi.(2hz.*ts./1000)
    v=E*a
    J=real.(E.*(conj.(v)./max.(abs.(v),1e-12)))
    abs.(v),hcat(J.*ts.*(a./tau)',J)
end
# Local contributions to the variance of each target under independent
# equal-variance errors on magnitude. Log-times, amplitudes, frequency fixed.
function fisher_weights(params)
    L=zeros(12,2)
    for j in axes(params,2)
        z=vcat(log.(params[1:3,j]),params[4:6,j])
        f,J=model(z,params[7,j])
        F=J'*J
        # Target gradients: log short T2* and 100 S(12.2)/S(0.03)
        g=100 .* (J[10,:].-J[1,:].*(f[10]/f[1])) ./ f[1]
        G=hcat([1.,0,0,0,0,0],g)
        h=J*((F+1e-8*tr(F)/6*I)\G)
        s=abs2.(h)
        L .+= s ./ sum(s,dims=1)
    end
    L .*= 12/size(params,2)
    w=0.2 .+ 0.8 .* vec(mean(L,dims=2))
    @assert isapprox(mean(w),1.) && minimum(w)>=0.2
    w,L
end
using LinearAlgebra, Statistics
# Translation-only ECC. displacements are shifts applied to the moving image,
# in (row,column) order, opposite sign to a backward sampling map.
function sample2(x,i,j)
    a=floor(Int,i); b=floor(Int,j)
    r=i-a; c=j-b
    @inbounds (1-r)*((1-c)*x[a,b]+c*x[a,b+1])+r*((1-c)*x[a+1,b]+c*x[a+1,b+1])
end
function ecc(ref,mov)
    N=size(ref,1)
    @assert size(ref)==size(mov)==(N,N)
    norm8(x)=round.(Float64,255 .* ((x.-minimum(x))./(maximum(x)-minimum(x))))
    f=norm8(ref); y=norm8(mov)
    gy=(circshift(y,(-1,0))-circshift(y,(1,0)))/2
    gx=(circshift(y,(0,-1))-circshift(y,(0,1)))/2
    q=zeros(2)
    tmp=zeros(length(y),4)
    before=cor(vec(f),vec(y))
    for k=1:10000
        n=0
        for j=2:N-1,i=2:N-1
            a=i+q[1]; b=j+q[2]
            if 2<=a<N-1 && 2<=b<N-1
                n+=1
                tmp[n,1]=f[i,j]
                tmp[n,2]=sample2(y,a,b)
                tmp[n,3]=sample2(gy,a,b)
                tmp[n,4]=sample2(gx,a,b)
            end
        end
        z=view(tmp,1:n,:)
        z.-=mean(z,dims=1)
        T=view(z,:,1); W=view(z,:,2); G=view(z,:,3:4)
        H=G'*G; a=G'*W; b=G'*T
        alpha=(dot(W,W)-dot(a,H\a))/(dot(W,T)-dot(b,H\a))
        @assert isfinite(alpha) && alpha>0
        step=H\(alpha*b-a)
        q.+=step
        @assert norm(q)<12*N/256
        if norm(step)<1e-5
            return -q,before,dot(T,W)/(norm(T)*norm(W)),k
        end
    end
    error("ECC no convergió")
end
function encode(raw,g,s,ramp)
    N=size(s,1)
    ns,nr,nc=size(raw)
    @assert ns*nr==length(g.w) && nc==size(s,3)
    b=CUDA.zeros(C32,N,N)
    for c=1:nc
        y=CuArray(vec(view(raw,:,:,c))) .* g.w .* ramp
        x=backward(g.p,y,N)
        @views b .+= conj.(s[:,:,c]).*x.*N
    end
    Array(b)
end
function direct(x,s,g)
    N=size(s,1)
    z=CUDA.zeros(C32,N,N)
    for c=1:size(s,3)
        sc=view(s,:,:,c)
        im=backward(g.p,g.w .* forward(g.p,sc.*x),N)
        z .+= conj.(sc).*im
    end
    z
end
function solve_maps(g,s,B,U,toe,cfg)
    N=size(s,1)
    # row per echo, column per pixel. For common S and k, the projected
    # multicoil normal is diagonal in the orthonormal temporal basis.
    rhs=U'*B
    C=zeros(C32,size(rhs));iters=Int[]; residuals=Float64[]
    op(v)=(toe ? normal(v,s,g) : direct(v,s,g))+Float32(cfg.tikhonov_param)*v
    for k=1:size(U,2)
        b=CuArray(reshape(C32.(rhs[k,:]),N,N))
        x,n=cg(op,b,Int(cfg.sense_max_iter),cfg.cg_tolerance)
        push!(iters,n)
        push!(residuals,norm(op(x)-b)/max(norm(b),eps(Float32)))
        C[k,:].=vec(cfg.filter_corners==1 ? filtered(x,g,1f0) : Array(x))
    end
    C32.(U*C),C,iters,residuals
end


operator_name(cfg)=cfg.engine=="mrireco" ? "MRIReco.jl $(pkgversion(MRIReco)) NFFTOp/CUDA.jl" : "NFFT.jl/CUDA.jl"

function prepare_joint(q)
    cfg=q.params
    n=Int(cfg.im_size)
    times=Float64.(collect(q.tes))
    nt=length(times)
    nodes=permutedims(npzread(joinpath(q.dir,"traj.npy")))
    shifts=zeros(2,nt)
    if cfg.joint_ecc==1
        cs=npzread(joinpath(q.dir,"cs.npy"))
        for j=2:nt
            shifts[:,j]=first(ecc(cs[1,:,:],cs[j,:,:]))
        end
    end
    g=plan_for(copy(nodes),Int(q.channels),n,cfg,true)
    rhs=zeros(C32,nt,n*n)
    rawrhs=similar(rhs)
    phases=zeros(nt)
    s=nothing
    patch(a,b)=round(Int,a*n/256):round(Int,b*n/256)
    for (j,path) in enumerate(q.files)
        raw=permutedims(npzread(path),(1,3,2))
        all(isfinite,raw) || error("Eco no finito")
        if j==1
            _,s,_=prepare(raw,g,n,Int(cfg.walsh_steps))
        end
        ramp=CuArray(C32.(cispi.(-2 .* (nodes'*shifts[:,j]))))
        b=encode(raw,g,s,ramp)
        if cfg.joint_phase==1
            phases[j]=angle(sum(b[patch(151,163),patch(124,142)]))
        end
        rhs[j,:].=vec(b).*cis(-phases[j])
        if "control" in q.methods
            unshifted=iszero(shifts[:,j]) ? b : encode(raw,g,s,CUDA.ones(C32,size(ramp)))
            rawrhs[j,:].=vec(unshifted).*cis(-phases[j])
        end
    end
    D,params=synth(times,MersenneTwister(20261222),12000)
    early=1 .+ cfg.early_weight .* exp.(-times./cfg.early_tau_ms)
    weights=Dict("uniform"=>ones(nt),"weighted"=>early)
    if "fisher" in q.methods
        times≈ts || error("TE incompatibles con Fisher")
        weights["fisher"]=first(fisher_weights(params))
    end
    (;g,s,rhs,rawrhs,shifts,phases,D,weights,n,nt,nodes)
end

function joint(q)
    cfg=q.params
    (;g,s,rhs,rawrhs,shifts,phases,D,weights,n,nt,nodes)=prepare_joint(q)
    bases=Dict("identity"=>Matrix{ComplexF64}(I,nt,nt))
    info=Dict()
    for m in q.methods
        family=m in ("control","m1","m2") ? "identity" : m=="m3" ? "uniform" :
               m in ("m4","w4d") ? "weighted" : m
        rank=family=="identity" ? nt : m in ("m3","m4","w4d") ? 4 : Int(cfg.subspace_rank)
        toe=m in ("m2","m4","uniform","weighted","fisher")
        U=get!(bases,family) do
            first(basis(D,weights[family]))
        end
        B=m=="control" ? rawrhs : rhs
        V=U[:,1:rank]
        projection_error=norm(B-V*(V'*B))/max(norm(B),eps(Float32))
        elapsed=@elapsed X,C,it,res=solve_maps(g,s,B,V,toe,cfg)
        all(isfinite,X) && all(isfinite,res) || error("Solución no finita")
        npzwrite(joinpath(q.dir,m*".npy"),permutedims(reshape(permutedims(X),n,n,nt),(3,1,2)))
        info[m]=(;iterations=sum(it),iterations_per_map=it,residuals=res,seconds=elapsed/nt,
                 solve_seconds=elapsed,rank,family,projection_error,reduced_rank=rank<nt,weights=get(weights,family,ones(nt)),
                 toeplitz=toe,registered=m != "control" && cfg.joint_ecc==1,scale=1,normal_error=g.err)
    end
    (;info,operator=operator_name(cfg),channels=q.channels,samples=size(nodes,2),
      shifts=[shifts[:,j] for j=1:nt],phases)
end
