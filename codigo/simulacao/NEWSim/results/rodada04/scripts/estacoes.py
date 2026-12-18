"""Tráfego T1, fila a bordo e rede de estações no mês de janeiro de 2027."""
from collections import deque
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from itertools import combinations, product
from pathlib import Path

import numpy as np
import pandas as pd

from modelo import (CATALOG, COORDS, DAY, DAYS, END, OUT, SEED, clock, state, site_ground,
                    clipped_windows, episodes, measure, airtime, union, write)
from arquiteturas import BRAZIL, select
from rede import interference

SITES={s['id']:s for s in CATALOG['sites']}


def coords(s):
    return (s['latitude'],s['longitude'],s.get('elevation_m') or 0)


BASE_STATIONS={
    'UnB':(-15.7616,-47.874,1030.23),
    'Vigo':(42.1700277778,-8.6880555556,447.),
}
EXTRA_SITES={'Manaus':'pan-001','Santa Maria':'amf-BR-SM3','Santarém':'pan-033',
             'Cerrado GO':'CHAPADA-1','Nordeste PE':'amf-BR-CST'}
STATIONS=BASE_STATIONS|{name:coords(SITES[site]) for name,site in EXTRA_SITES.items()}
NETWORKS={'E1':('UnB',),'E2':('UnB','Vigo'),
          'E3':('UnB','Vigo','Manaus','Santa Maria'),
          'E4':tuple(STATIONS),
          'E2+Manaus':('UnB','Vigo','Manaus'),'E2+Santa Maria':('UnB','Vigo','Santa Maria')}
SAMPLE5=('FAL','pan-001','amf-BR-SM3','amf-BR-CST','CHAPADA-1')
AMAZON={s['id'] for s in BRAZIL if str(s.get('state') or '').startswith(('Amazonas','Pará','Rondônia'))
        or s['id'] in ('amf-BR-Sa3','amf-BR-Cui')}
RATES=(9600,10**((59.8-15.8)/10),1_000_000)
FULL=10**6


def q(a,r=.95):
    return float(np.quantile(a,r)) if len(a) else np.nan


@lru_cache(maxsize=64)
def station_windows(sat,station,elevation):
    t=clock().times
    w=clipped_windows(t,site_ground(state(10,sat),STATIONS[station])[2],elevation)
    duration=w[:,1]-w[:,0]
    return w+np.column_stack((.1*duration,-.1*duration))


def station_union(orbit,stations,elevation):
    return [union(tuple(row) for station in stations for row in station_windows(sat,station,elevation))
            for sat in orbit.sats]


def opportunity(orbit,profile,site):
    t,d,e,rate,valid,pr,mar=measure(orbit,coords(site),profile)
    l,r=episodes(valid.any(axis=0),t,60)
    best=np.argmin(np.where(valid,d,np.inf),axis=0)
    return t,d,pr,valid,l,r,best


def terminal_traffic(orbit,profile,site,rng):
    t,d,pr,valid,l,r,best=opportunity(orbit,profile,site)
    payloads=[]
    cursor=1800.
    duration=airtime(profile,50)
    for lo,hi in zip(l,r):
        k=int(rng.integers(lo,max(lo+1,lo+(hi-lo)//3)))
        sat=best[k]
        first=t[k]+rng.uniform(0, min(2.,10-duration))
        sr=first+d[sat,k]/299792.458
        payloads.append((site['id'],first,sr,sat,50,pr[sat,k],t[lo],t[hi],0))
        delay=duration+1
        while cursor<=first and first+delay+duration<t[hi]:
            slot=int((first+delay)//10)
            sat=best[slot]
            batched=min(3,int((first-cursor)//1800)+1)
            if not valid[sat,slot]:
                break
            tx=first+delay
            payloads.append((site['id'],tx,tx+d[sat,slot]/299792.458,sat,16*batched,
                             pr[sat,slot],cursor,t[hi],1))
            cursor+=batched*1800
            delay+=duration+1
    return payloads


TRAFFIC_COLUMNS=('local','tx','rx','sat','bytes','p','geracao','los','tipo')


def receive(data,profile,seed=SEED):
    rng=np.random.default_rng(seed)
    if profile.id=='P3':
        received=rng.random(len(data))<data.p.to_numpy()
        return data[received].sort_values('rx').reset_index(drop=True)
    collisions,overlap,capacity=interference(data.rx.to_numpy(),np.full(len(data),-130.),
                                            rng.integers(0,3,len(data)),data.sat.to_numpy())
    received=collisions&capacity&(rng.random(len(data))<data.p.to_numpy())
    return data[received].sort_values('rx').reset_index(drop=True)


def discharge(data,windows,rate,buffer,profile,series=False):
    delivery=np.full(len(data),np.inf)
    discarded=np.zeros(len(data),dtype=bool)
    b=data.bytes.to_numpy()
    rx=data.rx.to_numpy()+airtime(profile,50)
    indices=data.sat.to_numpy()
    capacities=[]
    states=[]
    time_points=[]
    for sat,w in enumerate(windows):
        members=np.flatnonzero(indices==sat)
        cursor=0
        pending=deque()
        free=0.
        mem=0
        events=[]
        for i in members:
            current=rx[i]
            while pending and pending[0][0]<=current:
                _,released=pending.popleft()
                mem-=released
            if mem+b[i]>buffer:
                discarded[i]=True
                continue
            service=8*(b[i]+30)/rate
            ready=max(current,free)
            while cursor<len(w) and max(ready,w[cursor,0])+service>w[cursor,1]:
                cursor+=1
            depart=max(ready,w[cursor,0])+service if cursor<len(w) else np.inf
            free=depart
            pending.append((depart,b[i]))
            mem+=b[i]
            events.append((current,b[i]))
            if depart<END:
                delivery[i]=depart
                events.append((depart,-b[i]))
        points=np.array(sorted([(0,0),(END,0),*events]),dtype=float).reshape(-1,2)
        carried=np.cumsum(points[:,1])
        duration=np.diff(points[:,0])
        order=np.argsort(carried[:-1],kind='stable')
        weight=np.cumsum(duration[order])
        index=min(np.searchsorted(weight,.95*END),len(order)-1)
        max_buf=int(carried.max())
        time_p95=carried[:-1][order[index]]
        states.append(dict(sat=sat,recebidos_B=int(b[members].sum()),
                           descarte_B=int(b[members][discarded[members]].sum()),
                           entregues_B=int(b[members][np.isfinite(delivery[members])].sum()),
                           ocupado_max_B=max_buf,ocupado_p95_B=time_p95))
        if series:
            t=np.arange(0,END,600)
            current=np.searchsorted(points[:,0],t,side='right')-1
            time_points.extend(dict(sat=sat,tempo_dias=k/DAY,ocupado_B=value)
                               for k,value in zip(t,carried[current]))
        capacities.append(np.sum(w[:,1]-w[:,0])*rate/8)
    return delivery,discarded,states,np.sum(capacities),time_points


def metrics(data,arrival,discarded,stations,identifier,windows,capacity,mem,elev,rate,terminals):
    collected=data.bytes.to_numpy()
    good=np.isfinite(arrival)
    d=(arrival-data.tx.to_numpy())/3600
    all_sites={
        'todos':np.ones(len(data),dtype=bool),
        'FAL':data.local.eq('FAL').to_numpy(),
        'Amazônia':data.local.isin(AMAZON).to_numpy()
    }
    out=[]
    for name,group in all_sites.items():
        r=d[group&good]
        out.append(dict(dict(identifier),grupo=name,estacoes=stations,
                        mascara_down_deg=elev,taxa_util_bps=rate,terminais=terminals,
                        buffer_MB=mem/FULL,contatos_down_dia=sum(len(w) for w in windows)/DAYS,
                        min_down_dia=sum(np.sum(w[:,1]-w[:,0]) for w in windows)/60/DAYS,
                        coletados_B_dia=collected[group].sum()/DAYS,
                        capacidade_down_B_dia=capacity/DAYS,entregues_B_dia=collected[group&good].sum()/DAYS,
                        p50_h=q(r,.50),p95_h=q(r),p99_h=q(r,.99),max_h=np.max(r) if len(r) else np.nan,
                        recebidos=int(group.sum()),entregues=int((group&good).sum()),
                        descartados=int((group&discarded).sum()),censurados=int((group&~good&~discarded).sum()),
                        origem='T1 D2; máscara geométrica; contato útil 80%; fila FIFO sem ISL'))
    return out


def job(selection):
    tag,orbit,profile=selection
    rng=np.random.default_rng(SEED)
    events=pd.DataFrame([row for site in BRAZIL for row in terminal_traffic(orbit,profile,site,rng)],columns=TRAFFIC_COLUMNS)
    events=events.sort_values('tx')
    msg=[]
    memory=[]
    timeline=[]
    thresholds=[]
    minimum=[]
    configs={}
    for terminals in (5,41):
        inp=events if terminals==41 else events[events.local.isin(SAMPLE5)]
        actual=receive(inp,profile)
        keys=dict(opcao=tag,arquitetura=orbit.name,perfil=profile.key)
        for (name,network),elev in product(NETWORKS.items(),(5,10)):
            windows=station_union(orbit,network,elev)
            configs[(name,elev)]=windows
            for rate,mb in product(RATES,(1,8,64)):
                snap=tag=='crescimento' and name in ('E1','E2','E3','E4') and elev==10 and rate==9600 and mb==1 and terminals==41
                arrival,drop,buffer,cap,t=discharge(actual,windows,rate,mb*FULL,profile,snap)
                msg.extend(metrics(actual,arrival,drop,name,keys,windows,cap,mb*FULL,elev,rate,terminals))
                for row in buffer:
                    sat=orbit.sats[row['sat']]
                    period=2*np.pi*np.sqrt((6378.135+sat[0])**3/398600.8)/DAY
                    memory.append(dict(keys,estacoes=name,mascara_down_deg=elev,taxa_util_bps=rate,
                                       terminais=terminals,buffer_MB=mb,bytes_por_orbita=row['recebidos_B']*period/DAYS,
                                       recebidos_B_dia=row['recebidos_B']/DAYS,**row))
                timeline.extend(dict(keys,estacoes=name,**s) for s in t)
        if terminals!=41:
            continue
        for count in range(1,len(STATIONS)+1):
            for extra in combinations(tuple(k for k in STATIONS if k!='UnB'),count-1):
                network=('UnB',)+extra
                windows=station_union(orbit,network,10)
                ar,dr,mem,cap,_=discharge(actual,windows,9600,FULL,profile)
                m=metrics(actual,ar,dr,'+'.join(network),keys,windows,cap,FULL,10,9600,41)
                fal=m[1]; am=m[2]
                thresholds.append(dict(keys,n_estacoes=count,estacoes='+'.join(network),
                                       fal_p95_h=fal['p95_h'],amazonia_p95_h=am['p95_h'],
                                       fal_entregues=fal['entregues'],amazonia_entregues=am['entregues'],
                                       fal_fracao_entregue=fal['entregues']/fal['recebidos'] if fal['recebidos'] else 0,
                                       amazonia_fracao_entregue=am['entregues']/am['recebidos'] if am['recebidos'] else 0,
                                       memoria_max_B=max((x['ocupado_max_B'] for x in mem),default=0),
                                       fal_censurados=fal['censurados'],amazonia_censurados=am['censurados']))
        for goal in (1,3,6,12):
            candidates=[s for s in thresholds if s['fal_p95_h']<=goal and s['amazonia_p95_h']<=goal
                        and s['fal_fracao_entregue']>=.95 and s['amazonia_fracao_entregue']>=.95]
            best=min(candidates,key=lambda s:(s['n_estacoes'],s['amazonia_p95_h'])) if candidates else None
            minimum.append(dict(keys,meta_h=goal,n_estacoes=best['n_estacoes'] if best else None,
                                estacoes=best['estacoes'] if best else None))
    return msg,memory,timeline,thresholds,minimum


def main():
    rows=([],[],[],[],[])
    for selection in select(pd.read_csv(OUT/'rodada04-arquiteturas.csv')):
        for x,y in zip(rows,job(selection)):
            x.extend(y)
        print(selection[0], 'carga e estações concluídas',flush=True)
    for x,name in zip(rows,('estacoes','memoria','memoria-tempo','estacoes-subconjuntos','estacoes-minimo')):
        write(x,'rodada04-'+name+'.csv')
    write([dict(estacao=k,latitude=v[0],longitude=v[1],altitude_m=v[2],
                origem=('Moreira et al., Tab. 2' if k=='UnB' else 'Round 03; cota da referência Ka' if k=='Vigo'
                        else 'Candidata hipotética nas coordenadas do cadastro NEWSim, '+EXTRA_SITES[k]))
           for k,v in STATIONS.items()],'rodada04-estacoes-coordenadas.csv')


if __name__=='__main__':
    main()
