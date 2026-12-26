# Reliability is separate from convergence. Fixed parameters do not carry
# sampling uncertainty. Use the same relative T2* limit as the map service.
function quality(result,model,slots,p,sd,valid)
    reasons=String[]
    valid || push!(reasons,"Sin convergencia")
    limit=parse(Float64,get(ENV,"T2_ROI_MAX_REL_STD","0.5"))
    isfinite(limit) && limit>0 || error("Invalid T2_ROI_MAX_REL_STD")
    names=model===:mono ? ("S0","T2","sigma") : ("f_bw","T2_bw","f_pw","T2_pw","S0","T2_bm")
    for (i,j) in enumerate(slots)
        model===:bi && continue # reference fit without covariance
        j in (2,4,6) || continue
        val=sd[i]
        if isnothing(val) || !isfinite(val) || val<=0 || p[j]<=0
            push!(reasons,"$(names[j]) sin incertidumbre estimable")
        elseif val>limit*abs(p[j])
            push!(reasons,@sprintf("%s con DE relativa %.1f%% (umbral %.1f%%)",names[j],100val/abs(p[j]),100limit))
        end
    end
    merge(result,(;converged=valid,fiable=valid && result.fiable && isempty(reasons),
                  motivos_fiabilidad=reasons,max_rel_std=limit))
end
