"""Benchmark-only instrumentation in a temporary copy. No edits to the running service."""
import tempfile
import shutil
import t2_julia
import benchmark_frequency as bench

probe = """
    l,h=copy(lo),copy(hi)
    target=log(q.test_us)
    l[4]=h[4]=h[2]=target
    fixed=map(fits) do r
        solve(r.p,cs,l,h)
    end
    alt=argmin(r->r.val,fixed)
    diag=(;amplitudes=x[[1,3,5]],fixed_us=q.test_us,fixed_ok=alt.ok,
        fixed_delta=2(alt.val-best.val),fixed_amplitudes=alt.p[[1,3,5]])
    (;diag,frequency_sd_fitted_hz="""

prior = {}
def checked(op, **kw):
    key = (tuple(kw["te"]), kw["engine"]["starts"])
    hz = kw["hz"]
    first = hz == 82
    out = t2_julia.evaluate(op,test_us=prior.get(key,10000.) if not first else 10000.,**kw)
    if first:
        prior[key]=out["sectors"][0]["pw"]["us"]
    return out


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as d:
        project = shutil.copytree(t2_julia.PROJECT,bench.Path(d)/"julia")
        f=project/"unified.jl"
        code=f.read_text()
        assert code.count("    (;frequency_sd_fitted_hz=")==1
        f.write_text(code.replace("    (;frequency_sd_fitted_hz=",probe))
        t2_julia.PROJECT=project
        bench.evaluate=checked
        for args in bench.cases():
            bench.run(*args,diagnostic=True)
        t2_julia.close()
