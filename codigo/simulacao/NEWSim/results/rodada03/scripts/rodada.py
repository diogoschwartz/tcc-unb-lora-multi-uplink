"""Triagem orbital, de enlace e de encaminhamento da Rodada 03."""
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from itertools import product
from pathlib import Path
import json
import os
import sys

import numpy as np
import pandas as pd

HERE=Path(__file__).resolve().parent
OUT=HERE.parent
sys.path.insert(0,str(OUT.parents[1]/'scripts'))
from executar import C, CATALOG, COORDS, DAY, DAYS, START, TimeGrid, utc, stats
from enlace import EDGES, PDR, LOW, HIGH, airtime
from finalistas import ecef, site_ground, linear_windows, physical_sso, satellites

ALTS=(350,400,460,500,550,600,700)
FREQ=(401.5,868.1,915.)
EIRP=16
RX_GAIN=8
LOSSES=6
SENS=-137
MARGIN=3
RESERVE=275
GROUND=(-15.7616,-47.874,1030.23)
UVIGO=(42.1700277778,-8.6880555556,447.)
SEED=20261127
TOA=airtime(50,12)
HORIZON=DAYS*DAY

LAYOUTS=tuple((n,p) for n in (1,2,3,4,6,9,12) for p in range(1,5)
              if n%p==0 and (p<4 or n==12))
STAMP=pd.Timestamp.now(tz='UTC').isoformat()

def write(data,name):
    path=OUT/name
    tmp=path.with_name(path.name+'.tmp')
    data.assign(versao='rodada03-1.0',executado_utc=STAMP).to_csv(tmp,index=False,float_format='%.6f')
    tmp.replace(path)

def slant(alt,elevation):
    earth=6378.135
    el=np.deg2rad(elevation)
    return np.sqrt((earth+alt)**2-(earth*np.cos(el))**2)-earth*np.sin(el)

def loss(d,f):
    return 20*np.log10(4*np.pi*d*f*1e6/C)

def min_elevation(alt,f,eirp=EIRP,reserve=MARGIN):
    reach=C/(4*np.pi*f*1e6)*10**((eirp+RX_GAIN-LOSSES-SENS-reserve)/20)
    if reach<alt:
        return np.inf
    a=6378.135+alt
    r=6378.135
    sine=(a*a-r*r-reach*reach)/(2*r*reach)
    return np.rad2deg(np.arcsin(np.clip(sine,0,1)))

def budget():
    rows=[]
    for alt,e,f,p in product(ALTS,(5,10,20,30,45,90),FREQ,(14,16)):
        d=slant(alt,e)
        fspl=loss(d,f)
        rx=p+RX_GAIN-LOSSES-fspl
        rows.append(dict(alt_km=alt,elevacao_deg=e,freq_mhz=f,eirp_dbm=p,
                         distancia_km=d,fspl_db=fspl,potencia_rx_dbm=rx,margem_db=rx-SENS,
                         elevacao_margem_0_deg=min_elevation(alt,f,p,0),
                         elevacao_margem_3_deg=min_elevation(alt,f,p,3),
                         classe_arrasto='curta' if alt<=400 else 'média' if alt<=550 else 'longa',
                         origem='SGP4 WGS72 / FSPL esférico / sensibilidade de referência −137 dBm'))
    write(pd.DataFrame(rows),'rodada03-altitude-enlace.csv')

def episodes(mask,t,minimum=0):
    edges=np.flatnonzero(np.diff(np.r_[False,mask,False]))
    l,r=edges[::2],np.minimum(edges[1::2],len(t)-1)
    good=t[r]-t[l]>=minimum
    return l[good],r[good]

def clipped_windows(t,a,mask=5):
    return np.array(linear_windows(t,a,mask)).reshape(-1,2)

@lru_cache(maxsize=1)
def grid():
    return TimeGrid(START,DAYS,10)

def geometry(alt,inc,raan,mean,coords=COORDS,uvigo=False,bstar=0):
    g=grid()
    model=g.satellite(alt,inc,raan,mean,bstar)
    state=ecef(g,model)
    dist,speed,el=site_ground(state,coords)
    down=clipped_windows(g.times,site_ground(state,UVIGO if uvigo else GROUND)[2],10)
    return dist,speed,el,np.abs(np.gradient(speed,g.step,edge_order=2)),down

def constellation(n,p,spread):
    return [(round(spread*j/p,8),round(360*k/(n//p),8)) for j,k in product(range(p),range(n//p))]

def downlink(tx,w,delay=10):
    result=np.full(len(tx),np.inf)
    if not len(w):
        return result
    ready=tx+TOA
    i=np.searchsorted(w[:,1],ready+delay,side='left')
    ok=i<len(w)
    result[ok]=np.maximum(ready[ok],w[i[ok],0])+delay
    return result

def qtile(a,p):
    return float(np.quantile(a,p)) if len(a) else np.nan

def fault_draw(scenario,contact,days=30):

    t0=np.random.default_rng(SEED).uniform(2*DAY,(days-2)*DAY,300)
    if len(contact):
        tx,arr,prob=contact.T
    else:
        tx=arr=prob=np.array([])
    rows={}
    for length in (1,6,24):
        notices=[]
        for j,t in enumerate(t0):
            rng=np.random.default_rng(SEED+length*1000+j)
            valid=(tx>=t+600)&(tx<t+length*3600)&(arr<HORIZON)
            possible=arr[valid][rng.random(valid.sum())<prob[valid]]
            if len(possible):
                notices.append((possible.min()-t)/3600)
        rows.update({f'queda{length}h_frac':len(notices)/len(t0),
                     f'queda{length}h_mediana_h':qtile(notices,.5)})
    return rows

def summary(alt,inc,n,p,spread,freq,mode,geo,stage='grade',transfer=True,
            downmask=10,scn=None,rate_limit=RESERVE,site='FAL'):
    g=grid()
    t=g.times
    distance,speed,elev,acc=np.stack([x[:4] for x in geo],axis=1)
    scale=freq*1e6/C
    rr=acc*scale
    equiv=rr*868.1/freq if transfer else rr
    margin=EIRP+RX_GAIN-LOSSES-SENS-loss(distance,freq)
    minimum=min_elevation(alt,freq)
    base=10 if mode=='sensibilidade_10' else 5
    effective=max(base,minimum)
    geometric=elev>=base
    observed=np.count_nonzero(geometric)
    doppler=(equiv>=rate_limit)
    affected=0
    for v,h in zip(geometric,doppler):
        l,r=episodes(v,t)
        ints=np.r_[0,np.cumsum(v&h)]
        affected+=int((ints[r]-ints[l]>0).sum())

    valid=(elev>=effective)&(margin>=MARGIN)&~doppler&(np.abs(speed)*scale<=20000)
    gl,gr=episodes(geometric.any(axis=0),t)
    ul,ur=episodes(valid.any(axis=0),t,60)

    best=np.argmin(np.where(valid,distance,np.inf),axis=0)
    idx=np.arange(len(t))
    sampled_bins=np.searchsorted(EDGES,equiv[best,idx],side='right')

    mid=(ul+ur-1)//2
    limit=t[ur]
    scheduled=np.concatenate([np.arange(int(np.ceil(t[a]/60))*60,b-TOA+.001,60,dtype=int)
                              for a,b in zip(ul,limit)]) if len(mid) else np.array([],dtype=int)
    slot=scheduled//int(g.step)
    if len(slot):
        slot=slot[valid.any(axis=0)[slot]]
        scheduled=t[slot]
    tx=t[mid]
    rec=np.full(len(mid),np.inf)
    cap_receive=np.full(len(slot),np.inf)
    for i,sat in enumerate(geo):
        which=best[mid]==i
        rec[which]=downlink(tx[which],sat[4])
        cand=best[slot]==i
        cap_receive[cand]=downlink(t[slot][cand],sat[4])
    known=rec<HORIZON
    known_slot=cap_receive<HORIZON
    par=np.column_stack((tx,rec,PDR[sampled_bins[mid]]))
    gp=stats(np.column_stack((t[gl],t[gr])))
    us=stats(np.column_stack((t[ul],t[ur])))
    expected=PDR[sampled_bins[slot[known_slot]]].sum()*50/DAYS
    probability= PDR[sampled_bins[mid]].mean() if len(mid) else np.nan
    delay=(rec[known]-tx[known])/3600
    weights=PDR[sampled_bins[mid[known]]]
    if len(delay):
        order=np.argsort(delay)
        cumul=np.cumsum(weights[order])
        if cumul[-1]>0:
            lat50,lat95=(delay[order[np.searchsorted(cumul,cumul[-1]*u)]] for u in (.5,.95))
        else:
            lat50=lat95=np.nan
    else:
        lat50=lat95=np.nan
    result=dict(escopo=stage,cenario=scn,local=site,alt_km=alt,inclinacao=inc,satelites=n,planos=p,
                abertura_raan=spread,freq_mhz=freq,mascara=mode,mascara_geometrica_deg=base,
                mascara_util_deg=effective,limiar_taxa_equivalente_hz_s=rate_limit,
                margem_exigida_db=MARGIN,margem_no_limite_db=(EIRP+RX_GAIN-LOSSES-SENS-loss(slant(alt,effective),freq)
                        if np.isfinite(effective) else np.nan),
                fracao_contato_taxa_acima=np.count_nonzero(geometric&doppler)/observed if observed else 0,
                passagens_afetadas_dia=affected/DAYS,min_uteis_dia=(t[ur]-t[ul]).sum()/60/DAYS,
                pdr=probability,pdr_cp95_inf=LOW[sampled_bins[mid]].mean() if len(mid) else np.nan,
                pdr_cp95_sup=HIGH[sampled_bins[mid]].mean() if len(mid) else np.nan,
                bytes_central_um_por_janela=weights.sum()*50/DAYS,
                bytes_central_dia=expected,
                bytes_central_dia_cp95_inf=LOW[sampled_bins[slot[known_slot]]].sum()*50/DAYS,
                bytes_central_dia_cp95_sup=HIGH[sampled_bins[slot[known_slot]]].sum()*50/DAYS,
                tentativas_capacidade_dia=len(slot)/DAYS,
                censurados_oportunidade=int((~known).sum()),
                lat_p50_h=lat50,lat_p95_h=lat95,
                origem='SGP4, cadastro NEWSim e bins HIL parte4-hil.csv')
    for metric,val in gp.items():
        result['geo_'+metric]=val
    for metric,val in us.items():
        result['util_'+metric]=val
    demand={'D1':50*us['contatos_dia'],'D2':800.,'D3':1500.,'D4':4600.}
    per_window=expected/us['contatos_dia'] if us['contatos_dia'] else 0
    for code,value in demand.items():
        result[f'{code}_demanda_B_dia']=value
        result[f'{code}_margem_B_dia']=expected-value
        result[f'{code}_atende']=bool(us['contatos'] and expected>=value)
        result[f'{code}_janelas_necessarias']=int(np.ceil(value/per_window)) if per_window else None
    return result,par

def id_for(k,alt,n,p,f,mode):
    return f'{k}-H{alt}-N{n}-P{p}-F{f:g}-{mode}'

def grade_job(task):
    cls,alt,inc,spread,variants=task
    cache={}
    output=[]
    for n,p in variants:
        vals=[]
        for r,m in constellation(n,p,spread):
            if (r,m) not in cache:
                cache[r,m]=geometry(alt,inc,r,m)
            vals.append(cache[r,m])
        for mode in ('efetiva','sensibilidade_10'):
            scn=id_for(cls,alt,n,p,868.1,mode)
            result,contacts=summary(alt,inc,n,p,spread,868.1,mode,vals,scn=scn)
            result.update(classe=cls,planos=p,estado='concluído')
            result.update(fault_draw(scn,contacts))
            output.append(result)
    return output

def tasks():
    t=[('A',h,physical_sso(h),180,LAYOUTS) for h in ALTS[1:]]
    t.extend(('B',h,45.,360,LAYOUTS) for h in ALTS[1:])
    t.append(('C',400,51.6,360,LAYOUTS))
    for h,inc in product(ALTS[1:],(15,20,25,30)):
        t.append((f'D{inc}',h,inc,360,LAYOUTS))
    return t

def main():
    budget()
    batch=tasks()
    with ProcessPoolExecutor(max_workers=int(os.environ.get('NEWSIM_JOBS',8))) as pool:
        all_rows=[]
        for task,rows in zip(batch,pool.map(grade_job,batch)):
            all_rows.extend(rows)
            print(*task[:3],len(rows),'concluído',flush=True)
    grade=pd.DataFrame(all_rows)
    assert grade.cenario.nunique()==len(grade)
    write(grade,'rodada03-grade.csv')

if __name__=='__main__':
    main()
