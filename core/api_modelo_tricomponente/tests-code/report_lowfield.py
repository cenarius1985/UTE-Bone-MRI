"""Read-only diagnostics for independent low-field T2* fits."""
from pathlib import Path
import json,sys
import numpy as np
import pandas as pd
root=Path(sys.argv[1])
out=Path('docs/qa')
arms=['CS','M2_OFF','M2_ON']
def side_ok(side):
    return bool(side) and all(p["ok"] and p["delta"]>=-.001 for p in side) and side[-1]["delta"]>=3.84146
def read(prefix):
    rows=[]
    for arm in arms:
        for line in (root/f'{prefix}_{arm}.jsonl').read_text(encoding='utf-8-sig').splitlines():
            data=json.loads(line)
            r=data.pop('result')
            s=r['sectors'][0]
            rel=s['reliability']
            assert data['method']==arm and r["engine"]["tesla"]==.55
            row=dict(**data,pixels=s["count"],reliable=rel["reliable"],stable=s["stable"],near=r["near"],
                     reasons=" | ".join(rel["reasons"]),freq_ok=s["frequency_ok"],echo_ok=rel["echo_ok"],
                     max_echo_pct=rel["maximum_pct"],worst_te_us=rel["worst_te_us"],
                     max_freq_pct=max(abs(v['change_pct']) for v in s['sensitivity']),
                     b0=s['hz'],marrow_b0=r['marrow_hz'],fat_ms=r['fat']['us']/1000,
                     minus8_ms=s['sensitivity'][0]['pw_us']/1000,plus8_ms=s['sensitivity'][1]['pw_us']/1000)
            for name in ['pw','bw']:
                t=s[name]
                ci=t['interval']
                sides=s["profiles"][name]
                row.update({name+'_'+k:v for k,v in dict(ms=t['us']/1000,sd=ci['sd'],conditional=t['conditional_sd'],
                    local_closed=ci['closed'],lower_ms=ci['lower']/1000 if ci['lower'] else None,
                    upper_ms=ci['upper']/1000 if ci['upper'] else None,spread=t['spread'],
                    precision_ok=ci['closed'] and ci['sd']<=.5 and t['spread'] is not None and t['spread']<=.25,
                    profile=all(map(side_ok,sides)),left=side_ok(sides[0]),right=side_ok(sides[1]),
                    better=any(p['delta']<-.001 for side in sides for p in side),
                    failed=any(not p['ok'] for side in sides for p in side),
                    last_ms=sides[1][-1]['us']/1000).items()})
            assert (row['pw_profile'] and row['bw_profile'])==s['closed']
            row['te']='|'.join(map(str,row['te']))
            row['mid']='|'.join(row['mid'])
            rows.append(row)
    return pd.DataFrame(rows)
df=read('low')
keys=['subject','method','kind','label']
assert len(df)==870 and not df.duplicated(keys).any()
for key,g in df.groupby(['subject','kind','label']):
    assert len(g)==3 and g[['mask_hash','mid','te','seg']].nunique().max()==1
prev=pd.read_csv(out/'barrido-franjas.csv',dtype={'subject':str})
prev['label']='F'+prev.band.astype(str)+'.'+prev.component.astype(str)
cs=df.query("kind=='franjas' and method=='CS'").merge(prev,on=['subject','label'],validate='one_to_one')
assert len(cs)==114 and np.allclose(cs.pw_ms,cs.new_pw_ms) and cs.reliable.eq(cs.new_reliable).all()
ref=pd.read_csv(out/'fiabilidad-ajustes.csv',dtype={'subject':str})
meta=ref.query("roi=='full'")[['subject','method','mixed','job','te_us','mid','seg']]
df=df.merge(meta,on=['subject','method','mid','seg'],validate='many_to_one')
assert len(df)==870 and df.te.eq(df.te_us).all()
for token,code in [('Arranques','start'),('Perfiles','profile'),('Sensibilidad a frecuencia','freq'),('Incertidumbre','precision'),('Amplitud','amp'),('Componentes','separation'),('Campo','field'),('Sensibilidad a ecos','echo')]:
    df['fail_'+code]=df.reasons.str.contains(token,regex=False)
df['fail_count']=df.filter(regex='^fail_').sum(axis=1)
assert df.reliable.eq(df.fail_count==0).all()
df['pw_only']=df.pw_precision_ok & df.pw_profile & df.freq_ok & df.echo_ok & ~df.fail_start & ~df.fail_amp & ~df.fail_field & ~df.fail_separation
deep=read("deep")
assert len(deep)==870
df=df.merge(deep[keys+['reliable','pw_profile','bw_profile','pw_ms','pw_last_ms','pw_better','pw_failed']],on=keys,suffixes=('','_8'),validate='one_to_one')
assert np.allclose(df.pw_ms,df.pw_ms_8)
df['width_ms']=df.pw_upper_ms-df.pw_lower_ms
def stats(g):
    return pd.Series(dict(n=len(g),sujetos=g.subject.nunique(),fiables=g.reliable.sum(),estables=g.stable.sum(),
        mediana_ms=g.pw_ms.median(),de_log=g.pw_sd.median(),sin_de=g.pw_sd.isna().sum(),ic_cerrados=g.pw_local_closed.sum(),
        ancho_ic_ms=g.width_ms.median(),perfil_pw=g.pw_profile.sum(),perfil_bw=g.bw_profile.sum(),
        precision_pw=g.pw_precision_ok.sum(),precision_bw=g.bw_precision_ok.sum(),
        delta_eco_pct=g.max_echo_pct.median(),delta_frec_pct=g.max_freq_pct.median(),
        perfil_pw_8=g.pw_profile_8.sum(),fiables_8=g.reliable_8.sum()))
summary=df.groupby(['kind','method']).apply(stats,include_groups=False).reset_index()
subjects=df.groupby(['subject','kind','method']).agg(mixed=('mixed','first'),n=('label','size'),reliable=('reliable','sum'),pw_ms=('pw_ms','median'),sd=('pw_sd','median'),closed=('pw_local_closed','sum')).reset_index()
rng=np.random.default_rng(42)
rows=[]
for exclude in (False,True):
    wide=subjects[~subjects.mixed if exclude else subjects.subject.notna()].pivot(index='subject',columns=['kind','method'],values='sd')
    pairs=[((k,a),(k,b)) for k in ('franjas','reloj') for a,b in [('M2_OFF','CS'),('M2_ON','CS'),('M2_ON','M2_OFF')]]
    pairs+=[(('reloj',a),('franjas',a)) for a in arms]
    for a,b in pairs:
        d=(wide[a]-wide[b]).dropna().to_numpy()
        ci=np.quantile(np.median(rng.choice(d,(10000,len(d))),axis=1),[.025,.975])
        rows.append(dict(excluir_mixtos=exclude,A=' '.join(a),B=' '.join(b),n=len(d),menor_A=sum(d<0),mediana_A_menos_B=np.median(d),p025=ci[0],p975=ci[1]))
pairs=pd.DataFrame(rows)
print(pairs.round(4).to_string(index=False))
print(summary[['kind','method','ancho_ic_ms']])
print(df[~df.mixed].groupby(['kind','method']).reliable.sum())
print(df.groupby(['subject','kind','label']).reliable.all().sum())
if (root/"roi20.jsonl").is_file():
    runs=[]
    for line in (root/'roi20.jsonl').read_text(encoding='utf-8-sig').splitlines():
        record=json.loads(line)
        r=record['fit']
        s=r['sectors'][0]
        assert len(s['samples'])==20 and len(r['te'])==11
        for v in s['samples']:
            row=dict(roi=record['roi'],pixels=s['count'],**v)
            row["reasons"]=' | '.join(v["reasons"])
            for name in ('bw','pw','fat'):
                row[name+'_ms']=row.pop(name+'_us')/1000
            for name in ('lower','upper'):
                value=row.pop(name)
                row[name+'_ms']=value/1000 if value else None
            runs.append(row)
    runs=pd.DataFrame(runs)
    assert len(runs)==120
    summary20=runs.groupby('roi').agg(px=('pixels','first'),convergentes=('converged','sum'),fiables=('reliable','sum'),
        min_ms=('pw_ms','min'),q1_ms=('pw_ms',lambda x:x.quantile(.25)),mediana_ms=('pw_ms','median'),
        q3_ms=('pw_ms',lambda x:x.quantile(.75)),max_ms=('pw_ms','max')).reset_index()
    print(summary20.round(5).to_string(index=False))
from openpyxl.styles import PatternFill,Font
from openpyxl.utils import get_column_letter
from openpyxl import load_workbook
def book(path,tables):
    with pd.ExcelWriter(path,engine='openpyxl') as w:
        for name,d in tables.items():
            d.to_excel(w,index=False,sheet_name=name)
            sheet=w.sheets[name]
            sheet.auto_filter.ref=sheet.dimensions
            sheet.freeze_panes="C2"
            for j,c in enumerate(d.columns,1):
                sheet.column_dimensions[get_column_letter(j)].width=48 if c=='reasons' else max(15,len(c)+3)
                h=sheet.cell(1,j)
                h.fill=PatternFill('solid',fgColor='134F60')
                h.font=Font(color="FFFFFF",bold=True)
                for i in range(2,len(d)+2):
                    v=sheet.cell(i,j)
                    if isinstance(v.value,float):v.number_format='0.00000'
                    if c=='reliable' and v.value:v.fill=PatternFill('solid',fgColor='A8E6CE')
    assert list(load_workbook(path,read_only=True).sheetnames)==list(tables)
book(out/'bajo-campo-t2.xlsx',{'Resumen':summary,'Pareados':pairs,'Sujetos':subjects,'Ajustes':df,'Fiables':df[df.reliable]})
if (root/'roi20.jsonl').is_file():
    book(out/'roi-m2-repeticiones.xlsx',{'Resumen':summary20,'Ejecuciones':runs})
df.to_csv(out/'bajo-campo-ajustes.csv',index=False,encoding='utf-8-sig')
