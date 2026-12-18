"""Sensibilidades orbitais, cobertura dos 57 sítios e alternativas SSO."""
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
from itertools import product
import os

import numpy as np
import pandas as pd
from skyfield.api import wgs84

from executar import C, CATALOG, COORDS, DAYS, OUTPUT, START, TimeGrid, csv, stats, union, utc

from enlace import EDGES, PDR

FINALISTS=((350,15,3,3,5),(600,25,6,2,5),(400,20,12,3,5))


def satellites(grid, alt, inc, n, p, f=0, r0=0, m0=0, spread=360, bstar=0):
    return [grid.satellite(alt,inc,(r0+spread*j/p)%360,(m0+360*k/(n/p)+360*f*j/n)%360,bstar)
            for j,k in product(range(p),range(n//p))]


def physical_sso(alt):
    r=6378.135
    a=r+alt
    speed=np.sqrt(398600.8/a**3)
    drift=np.deg2rad(0.98564736)/86400
    return np.rad2deg(np.arccos(-drift/(1.5*1.08262668e-3*speed*(r/a)**2)))


def sensitivity(task):
    (alt,inc,n,p,mask),kind,f,r,m,spread,start,bstar=task
    grid=TimeGrid(start,DAYS)
    windows=[]
    sats=satellites(grid,alt,inc,n,p,f,r,m,spread,bstar)
    for sat in sats:
        windows.extend(grid.contacts(grid.ground([sat],COORDS),(mask,))[mask])
    return dict(tipo=kind,alt_km=alt,inclinacao=inc,satelites=n,planos=p,mascara=mask,fase=f,raan=r,
                fase_global=m,abertura_raan=spread,epoch_utc=utc(start),bstar=bstar,
                **stats(union(windows)))


def ecef(grid,sat):
    jd,frac,a,b,w=grid.frames
    err,r,v=sat.sgp4_array(jd,frac)
    if err.any():
        raise ValueError(f"SGP4: {np.unique(err)}")
    x,y,z=r.T
    vx,vy,vz=v.T
    px,py=a*x+b*y,-b*x+a*y
    return (np.stack((px,py,z)), np.stack((a*vx+b*vy+w*py,-b*vx+a*vy-w*px,vz)))


def site_ground(ecef_state,coords):
    pos,vel=ecef_state
    origin=wgs84.latlon(*coords).itrs_xyz.km
    lat,lon=np.deg2rad(coords[:2])
    up=np.array([np.cos(lat)*np.cos(lon),np.cos(lat)*np.sin(lon),np.sin(lat)])
    delta=pos-origin[:,None]
    d=np.linalg.norm(delta,axis=0)
    v=np.einsum('ij,ij->j',delta,vel)/d
    angle=np.rad2deg(np.arcsin(np.clip(up@delta/d,-1,1)))
    return d,v,angle


def linear_windows(t, angle, mask=5):
    e=np.flatnonzero(np.diff(np.r_[False,angle>=mask,False]))
    l,r=e[::2],e[1::2]
    first=np.maximum(l-1,0)
    last=np.minimum(r,len(t)-1)
    right=r-1
    left_fraction=np.divide(mask-angle[first],angle[l]-angle[first],out=np.zeros(len(l)),
                            where=angle[l]!=angle[first])
    right_fraction=np.divide(mask-angle[right],angle[last]-angle[right],out=np.zeros(len(r)),
                             where=angle[last]!=angle[right])
    a=t[first]+left_fraction*(t[l]-t[first])
    b=t[right]+right_fraction*(t[last]-t[right])
    return list(zip(a,b))


def coverage(task):
    alt,inc,n,p,mask=task
    grid=TimeGrid(START,DAYS)
    state=[ecef(grid,sat) for sat in satellites(grid,alt,inc,n,p)]
    results=[]
    relay_sites=[(g["latitude"],g["longitude"],g.get("elevation_m") or 0)
                 for g in CATALOG["simulation_request"]["ground_stations"]]
    relay=[union(window for rx in relay_sites for window in
                 linear_windows(grid.times,site_ground(sat,rx)[2],10)) for sat in state]
    for site in CATALOG['sites']:
        xyz=(site['latitude'],site['longitude'],site.get('elevation_m') or 0)
        windows=[]
        best=np.full(len(grid.times),np.inf)
        best_prob=np.zeros_like(best)
        best_sat=np.full(len(best),-1)
        for i,sat in enumerate(state):
            d,v,elevation=site_ground(sat,xyz)
            windows.extend(linear_windows(grid.times,elevation,mask))
            rate=np.abs(np.gradient(v,grid.step))*868.1e6/C
            passed=(16+8-6+137-20*np.log10(4*np.pi*d*868.1e6/C)>=0)&(elevation>=mask)
            better=passed&(rate<275)&(np.abs(v)*868.1e6/C<=20000)&(d<best)
            best[better]=d[better]
            best_prob[better]=PDR[np.searchsorted(EDGES,rate[better],side="right")]
            best_sat[better]=i
        good=np.isfinite(best)
        edges=np.flatnonzero(np.diff(np.r_[False,good,False]))
        left=edges[::2]
        right=np.minimum(edges[1::2],len(best)-1)
        qualifies=(right-left)*grid.step>=60
        left,right=left[qualifies],right[qualifies]
        useful=np.column_stack((grid.times[left],grid.times[right]))
        metrics=stats(useful)
        centers=(left+right)//2
        receive=grid.times[centers]+2.793472
        delivery=np.full(len(receive),np.inf)
        for i,options in enumerate(relay):
            if not len(options):
                continue
            assigned=np.flatnonzero(best_sat[centers]==i)
            index=np.searchsorted(options[:,1],receive[assigned]+10)
            fits=index<len(options)
            local=assigned[fits]
            delivery[local]=np.maximum(receive[local],options[index[fits],0])+10
        valid=delivery<=grid.times[-1]
        latency=(delivery[valid]-grid.times[centers[valid]])/3600
        results.append(dict(alt_km=alt,inclinacao=inc,satelites=n,planos=p,mascara=mask,
                            local=site['id'],nome=site['name'],pais=site.get('country'),
                            fontes='|'.join(site['source_ids']),
                            altitude_imputada=site.get('elevation_m') is None,
                            **stats(union(windows)),
                            uteis_dia=metrics['contatos_dia'],maior_hiato_util_h=metrics['maior_hiato_h'],
                            pdr_sem_colisao=(best_prob[centers].mean() if len(centers) else None),
                            bytes_dia_central_esperados=best_prob[centers[valid]].sum()*50/DAYS,
                            oportunidades_relay_censuradas=int((~valid).sum()),
                            relay_p95_h=np.quantile(latency,.95) if len(latency) else None))
    return results


def main():
    jobs=int(os.getenv('NEWSIM_JOBS','6'))
    mode=os.environ.get('NEWSIM_EXT_MODE','all')
    if mode in ('coverage','all'):
        with ProcessPoolExecutor(max_workers=min(jobs,3)) as pool:
            data=pd.DataFrame([row for group in pool.map(coverage,FINALISTS) for row in group])
        csv(data,OUTPUT/'parte6-cobertura.csv')
        cohorts=pd.concat([data.assign(grupo='todos_57'),
                           data[data.local=='FAL'].assign(grupo='FAL'),
                           data[data.local=='CHAPADA-1'].assign(grupo='piloto_Chapada'),
                           data.assign(grupo=data.fontes.str.split('|')).explode('grupo')])
        grouped=cohorts.groupby(['satelites','grupo']).agg(
            sitios=('local','nunique'),sem_geometria=('contatos',lambda x:(x==0).sum()),
            sem_contato_util=('uteis_dia',lambda x:(x==0).sum()),
            contatos_uteis_dia_p10=('uteis_dia',lambda x:x.quantile(.10)),
            hiato_util_h_p50=('maior_hiato_util_h','median'),
            hiato_util_h_p95=('maior_hiato_util_h',lambda x:x.quantile(.95)),
            hiato_util_h_max=('maior_hiato_util_h','max'),
            bytes_central_dia_p50=('bytes_dia_central_esperados','median')).reset_index()
        csv(grouped,OUTPUT/'parte6-grupos.csv')
        print(f'Parte 6: {len(data)} resultados sítio/finalista',flush=True)
    if mode in ('sensitivity','all'):
        tasks=[]
        for config in FINALISTS:
            for r,m in product((0,90,180,270),repeat=2):
                tasks.append((config,'orientacao_delta',0,r,m,360,START,0))
            for f in range(1,config[3]):
                tasks.append((config,'fase_walker_delta',f,0,0,360,START,0))
            for month in (4,7):
                epoch=datetime(2027,month,1,tzinfo=timezone.utc).timestamp()
                tasks.append((config,'epoca_delta',0,0,0,360,epoch,0))
        tasks.append((FINALISTS[0],'comparacao_walker_star',0,0,0,180,START,0))
        for alt in (350,400):
            for b in (0,1e-4,5e-4):
                tasks.append(((alt,15,3,3,5),'arrasto_bstar',0,0,0,360,START,b))
        for alt in (350,400,500,600):
            tasks.append(((alt,physical_sso(alt),1,1,5),'sso_auxiliar_j2',0,0,0,360,START,0))
        with ProcessPoolExecutor(max_workers=jobs) as pool:
            result=pd.DataFrame(list(pool.map(sensitivity,tasks)))
        csv(result,OUTPUT/'parte3-sensibilidades.csv')
        print(f'Parte 3: {len(result)} sensibilidades executadas',flush=True)


if __name__=='__main__':
    main()
