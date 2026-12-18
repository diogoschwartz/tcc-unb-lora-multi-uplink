"""Ensaio estocástico LoRa e encaminhamento por estação terrestre."""
from collections import deque
from concurrent.futures import ProcessPoolExecutor
from itertools import product
import os

import numpy as np
import pandas as pd

from executar import C, CATALOG, COORDS, DAY, DAYS, OUTPUT, START, TimeGrid, csv, union
from enlace import EDGES, PDR, airtime
from finalistas import FINALISTS, linear_windows, satellites

COUNTS=(1,5,10,25,50,100)
REPS=30
SEED=20261127
CHANNELS=3
PATHS=8
AIR=airtime(50,12)
BUFFER=128
DOWN_RATE=9600
DOWN_FRAME=80

def prepare(config, coords=COORDS):
    alt,inc,n,p,mask=config
    grid=TimeGrid(START,DAYS)
    constellation=satellites(grid,alt,inc,n,p)
    distance,radial,elev=np.array([grid.ground([sat],coords) for sat in constellation]).transpose(1,0,2)
    rx=16+8-6-20*np.log10(4*np.pi*distance*868.1e6/C)
    rate=np.abs(np.gradient(radial,grid.step,axis=1))*868.1e6/C
    allowed=(elev>=mask)&(rx>=-137)&(np.abs(radial)*868.1e6/C<=20000)&(rate<275)
    valid=allowed.any(axis=0)
    best=np.argmax(np.where(allowed,rx,-np.inf),axis=0)
    col=np.arange(len(grid.times))
    power=rx[best,col]
    probability=PDR[np.searchsorted(EDGES,rate[best,col],side='right')]
    velocity=distance[best,col]/C
    boundaries=np.flatnonzero(np.diff(np.r_[False,valid,False]))
    a=boundaries[::2]
    b=np.minimum(boundaries[1::2],len(grid.times)-1)

    good=(b-a)*grid.step>=60
    first,last=a[good],b[good]-1
    ground_contacts=[]
    contacts_by_station=[]
    for gs in CATALOG['simulation_request']['ground_stations']:
        coords=(gs['latitude'],gs['longitude'],gs.get('elevation_m') or 0)
        per_sat=[linear_windows(grid.times,grid.ground([sat],coords)[2],10) for sat in constellation]
        contacts_by_station.append(per_sat)
        ground_contacts.append(dict(station=gs['id'],altitude_m=coords[2],
                                    altitude_imputada=gs.get('elevation_m') is None,
                                    contatos=sum(len(w) for w in per_sat)))
    lodestar=[union(g) for g in contacts_by_station[0]]
    both=[union(a+b) for a,b in zip(*contacts_by_station)]
    return grid.step,first,last,best,power,probability,velocity,lodestar,both,ground_contacts

def interference(times,power,channels,sats):
    """Captura por soma de energia co-SF; referência sem captura em paralelo."""
    survive=np.ones(len(times),dtype=bool)
    any_overlap=np.zeros(len(times),dtype=bool)
    capacity=np.ones(len(times),dtype=bool)
    for sat in np.unique(sats):
        ix=np.flatnonzero(sats==sat)
        ix=ix[np.argsort(times[ix],kind='stable')]
        t=times[ix]
        capacity[ix]=np.arange(len(t))-np.searchsorted(t,t-AIR,side='right')<PATHS
        for ch in range(CHANNELS):
            group=ix[channels[ix]==ch]
            t=times[group]
            if not len(t):
                continue
            watts=10**(power[group]/10)
            relative=t-t[0]
            prefix=np.r_[0,np.cumsum(watts)]
            weighted=np.r_[0,np.cumsum(watts*relative)]
            l=np.searchsorted(relative,relative-AIR,side='right')
            r=np.searchsorted(relative,relative+AIR)
            i=np.arange(len(t))
            energy=((AIR-relative)*(prefix[i]-prefix[l])+weighted[i]-weighted[l] +
                    (AIR+relative)*(prefix[r]-prefix[i+1])-weighted[r]+weighted[i+1])
            any_overlap[group]=(r-l)>1
            survive[group]=energy<=watts*AIR*10**(-.6)
    return survive,any_overlap,capacity

def deliver(received,sats,arrivals,ground):
    """Fila FIFO por satélite, buffer limitado e transmissões somente durante contato."""
    deliveries=np.full(len(received),np.inf)
    overflow=0
    service=DOWN_FRAME*8/DOWN_RATE
    for sat, windows in enumerate(ground):
        ix=np.flatnonzero(received&(sats==sat))
        if not len(ix) or not len(windows):
            continue
        ix=ix[np.argsort(arrivals[ix],kind='stable')]
        wi=0
        free=0.
        pending=deque()
        for packet in ix:
            t=arrivals[packet]
            while pending and pending[0]<=t:
                pending.popleft()
            if len(pending)>=BUFFER:
                overflow+=1
                continue
            ready=max(t,free)
            while wi<len(windows) and max(ready,windows[wi,0])+service>windows[wi,1]:
                wi+=1
            if wi==len(windows):
                pending.append(np.inf)
                continue
            free=max(ready,windows[wi,0])+service
            pending.append(free)
            deliveries[packet]=free
    return deliveries,overflow

def alert(tx,delivery,expected,fault):
    order=np.argsort(expected,kind='stable')
    hits={1:[],2:[]}
    streak=0
    horizon=DAY*DAYS
    for v in order:
        deadline=expected[v]
        if deadline>=horizon:
            continue
        streak=0 if delivery[v]<=deadline else streak+1
        if streak in hits:
            hits[streak].append((deadline,tx[v]))
    result={}
    for count,alarms in hits.items():
        valid=[deadline-fault for deadline,sent in alarms if sent>=fault and sent<fault+DAY]
        result[f'energia_{count}_h']=min(valid)/3600 if valid else None
        result[f'falsos_{count}']=sum(not(fault<=sent<fault+DAY) for _,sent in alarms)
    return result

def job(config):
    alt,inc,n,p,mask=config
    step,left,right,best,power,prob,flight,lode,both,gs=prepare(config)
    rows=[]
    eps=len(left)
    horizon=DAY*DAYS
    for count,rep in product(COUNTS,range(REPS)):
        seed=SEED+rep
        rng=np.random.default_rng(seed)
        indexes=rng.integers(left,right+1,size=(count,eps))

        channels=rng.integers(0,CHANNELS,size=count*eps)
        flat=indexes.ravel()
        sat=best[flat]
        tx=flat*step+rng.random(count*eps)*(step-AIR)
        arrival=tx+flight[flat]
        survive,overlap,capacity=interference(arrival,power[flat],channels,sat)
        fading=rng.random(int(np.ceil(horizon/(6*3600))))<.15
        pdr=prob[flat]*np.where(fading[(tx//(6*3600)).astype(int)],.5,1)
        fault=rng.uniform(3*DAY,horizon-3*DAY)
        generated=np.ones(count*eps,dtype=bool)
        generated[:eps]&=~((tx[:eps]>=fault)&(tx[:eps]<fault+DAY))

        if not generated.all():
            flags=interference(arrival[generated],power[flat][generated],channels[generated],sat[generated])
            for old,new in zip((survive,overlap,capacity),flags):
                old[generated]=new
        draw=rng.random(len(tx))
        received=generated&survive&capacity&(draw<pdr)
        for station,windows in (('LODESTAR',lode),('LODESTAR+UVIGO',both)):
            delivered,drops=deliver(received,sat,arrival+AIR,windows)

            expected,_=deliver(generated|~generated,sat,arrival+AIR,windows)
            expected=expected[:eps]+60
            valid=delivered<horizon
            latency=(delivered[valid]-tx[valid])/3600
            rows.append(dict(alt_km=alt,inclinacao=inc,satelites=n,planos=p,mascara=mask,
                             terminais=count,replica=rep,semente=seed,estacoes=station,
                             oportunidades=eps,tx=int(generated.sum()),sat_rx=int(received.sum()),
                             central=int(valid.sum()),perdas_buffer=drops,
                             censurados=int((received&~valid).sum())-drops,
                             colisao=np.mean(overlap[generated]),descarte_demod=np.mean(~capacity[generated]),
                             pdr_aloha=np.mean((~overlap&(draw<pdr))[generated]),
                             p50_h=np.quantile(latency,.5) if len(latency) else None,
                             p95_h=np.quantile(latency,.95) if len(latency) else None,
                             p99_h=np.quantile(latency,.99) if len(latency) else None,
                             max_h=latency.max() if len(latency) else None,
                             **alert(tx[:eps],delivered[:eps],expected,fault)))
    return rows,[dict(g,alt_km=alt,inclinacao=inc,satelites=n,planos=p) for g in gs]

def main():
    with ProcessPoolExecutor(max_workers=3) as pool:
        results=list(pool.map(job,FINALISTS))
    data=pd.DataFrame([row for rows,_ in results for row in rows])
    data['pdr_orbita']=data.sat_rx/data.tx
    data['pdr_central_ate_fim']=data.central/data.tx
    csv(data,OUTPUT/'parte5-replicas.csv')
    csv(pd.DataFrame([g for _,ground in results for g in ground]),OUTPUT/'parte5-estacoes.csv')
    keys=['alt_km','inclinacao','satelites','planos','terminais','estacoes']
    metrics=data.groupby(keys).agg(replicas=('replica','size'),
        pdr_orbita=('pdr_orbita','mean'),pdr_central=('pdr_central_ate_fim','mean'),
        pdr_central_p05_replica=('pdr_central_ate_fim',lambda x:x.quantile(.05)),
        pdr_central_p95_replica=('pdr_central_ate_fim',lambda x:x.quantile(.95)),
        latencia_p50_replicas_h=('p50_h','median'),latencia_p95_replicas_h=('p95_h','median'),
        latencia_p99_replicas_h=('p99_h','median'),latencia_max_h=('max_h','max'),
        sobreposicao=('colisao','mean'),aloha=('pdr_aloha','mean'),perdas_demod=('descarte_demod','mean'),
        censurados=('censurados','sum'),perdas_buffer=('perdas_buffer','sum'),
        energia_frac_1=('energia_1_h',lambda x:x.notna().mean()),energia_frac_2=('energia_2_h',lambda x:x.notna().mean()),
        alerta_energia_mediano_1_h=('energia_1_h','median'),alerta_energia_mediano_2_h=('energia_2_h','median'),
        falsos_1_medios=('falsos_1','mean'),falsos_2_medios=('falsos_2','mean')).reset_index()
    csv(metrics,OUTPUT/'parte5-metricas.csv')
    print(len(data),'réplicas em',len(metrics),'combinações')

if __name__=='__main__':
    main()
