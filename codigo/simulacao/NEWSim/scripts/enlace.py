"""Enlace por passagem e ensaio de políticas em oportunidades de 60 s."""
from collections import deque
from concurrent.futures import ProcessPoolExecutor
from itertools import product
import os

import numpy as np
import pandas as pd
from scipy.stats import beta

from executar import ALT, C, CATALOG, COORDS, CORE, DAYS, DAY, INC, MASKS, OUTPUT, START
from executar import TimeGrid, csv, sid, utc

BINS = CATALOG['simulation_request']['radio']['hil_bins']
EDGES=np.array([v['rate_min_hz_s'] for v in BINS][1:])
SUCCESS=np.array([v['received'] for v in BINS])
TOTAL=np.array([v['attempted'] for v in BINS])
PDR=SUCCESS/TOTAL
LOW=np.where(SUCCESS==0,0,beta.ppf(.025,SUCCESS,TOTAL-SUCCESS+1))
HIGH=np.where(SUCCESS==TOTAL,1,beta.ppf(.975,SUCCESS+1,TOTAL-SUCCESS))
PDR_EXT=np.r_[PDR,0]
LOW_EXT=np.r_[LOW,0]
HIGH_EXT=np.r_[HIGH,0]
SLOT=60
RADIOS=((401.5,12,50,-137,'fisico'),(868.1,12,50,-137,'fisico'),
        (915,12,50,-137,'fisico'),(915,9,50,-129,'au915_dwell400'),
        (915,10,11,-132,'au915_dwell400'))

POWERS=((14,'eirp_14'), (16,'eirp_16'), (24.5,'hardware_22_mais_3p5_menos_1'))
POLICIES=(('cega',np.inf),('elevacao',np.inf),('doppler250',250),('doppler275',275),('doppler300',300))

def airtime(payload,sf):
    symbols=8+5*max(0,np.ceil((8*(payload+13)-4*sf+44)/(4*(sf-2*(sf>=11)))))
    return (12.25+symbols)*2**sf/125000

def duty_cycle(mask, dt):
    chosen=np.zeros_like(mask)
    ledger=deque()
    cap=int(36//dt)
    for i in np.flatnonzero(mask):
        while ledger and (i-ledger[0])*SLOT>=3600+dt:
            ledger.popleft()
        if len(ledger)<cap:
            chosen[i]=True
            ledger.append(i)
    return chosen

def episode_bins(indices, includes, times, episodes):
    lo=np.searchsorted(times,episodes[:,0])
    hi=np.searchsorted(times,episodes[:,1])
    attempts=np.r_[0,includes.cumsum()]
    estimates=[np.r_[0,arr[indices].cumsum()] for arr in (PDR_EXT,LOW_EXT,HIGH_EXT)]
    return lo,hi,attempts,estimates

def link_job(task):
    alt,inc=task
    group=f'H{alt}-I{inc:g}'
    folder=OUTPUT/'enlace'
    paths=[folder/(group+s) for s in ('-resumo.csv','-episodios.csv.gz','-margens.csv.gz')]
    if all(p.exists() for p in paths):
        return group,'retomado'
    windows=pd.read_csv(OUTPUT/'grade'/f'{group}-contatos.csv.gz')
    passes=pd.read_csv(OUTPUT/'grade'/f'{group}-passagens.csv.gz')
    grid=TimeGrid(START,DAYS)
    grid_step=int(SLOT/grid.step)
    timing=grid.times[::grid_step][:-1]
    cache={}
    result,pass_link=[],[]
    for n,p in CORE:
        slices=[]
        for plane,slot in product(range(p),range(n//p)):
            key=round(360*plane/p,9),round(360*slot/(n//p),9)
            if key not in cache:
                satellite=grid.satellite(alt,inc,*key)
                d,v,el=grid.ground([satellite],COORDS)
                acceleration=np.gradient(v,grid.step,edge_order=2)
                cache[key]=np.stack([d[::grid_step][:-1],v[::grid_step][:-1],
                                     el[::grid_step][:-1],acceleration[::grid_step][:-1]])
            slices.append(cache[key])
        distances,speeds,elevations,accels=np.stack(slices,axis=1)
        for mask in MASKS:
            key=sid(alt,inc,n,p,mask)
            episodes=windows.loc[windows.cenario==key,['aos_s','los_s']].to_numpy()
            geometric=elevations>=mask
            any_geo=geometric.any(axis=0)
            for freq,sf,payload,sensitivity,band in RADIOS:
                toa=airtime(payload,sf)
                scale=freq*1e6/C
                fspl=20*np.log10(4*np.pi*distances*scale)
                rate=np.abs(accels)*scale
                variation=np.abs(speeds)*scale
                fit=variation<=20000
                model=sf==12
                for eirp,power_label in POWERS:
                    margin=eirp+8-6-fspl-sensitivity
                    for transfer in ('equivalente_868','absoluta') if model and freq!=868.1 else ('absoluta',):
                        bins=np.searchsorted(EDGES,rate*(868.1/freq if transfer=='equivalente_868' else 1),side='right')
                        for label,threshold in POLICIES:
                            permitted=geometric & (rate<threshold)
                            active=np.ones_like(any_geo) if label=='cega' else permitted.any(axis=0)
                            best=np.argmin(np.where(permitted,distances,np.inf),axis=0)
                            col=np.arange(timing.size)
                            viable=(margin[best,col]>=0)&fit[best,col]&permitted[best,col]
                            index=np.where(viable,bins[best,col],len(PDR))
                            budgets=[('sem_limite_imposto',active)]
                            if freq==868.1:
                                budgets.append(('sensibilidade_1pct_hora',duty_cycle(active,toa)))
                            for budget,selected in budgets:
                                index_budget=np.where(selected,index,len(PDR))
                                totals=np.bincount(index_budget,minlength=len(PDR)+1)
                                attempted=int(selected.sum())
                                expected=float(totals[:len(PDR)]@PDR) if model else None
                                low=float(totals[:len(PDR)]@LOW) if model else None
                                high=float(totals[:len(PDR)]@HIGH) if model else None
                                head=dict(cenario=key,local='FAL',freq_mhz=freq,sf=sf,
                                          modo=band,transferencia=transfer,potencia=power_label,
                                          eirp_dbm=eirp,politica=label,orcamento=budget)
                                result.append(dict(head,aplicacao_B=payload,airtime_s=toa,tentativas=attempted,
                                                   oportunidades_com_margem=int((viable&selected).sum()),
                                                   oportunidades_mascara=int(any_geo.sum()),
                                                   oportunidades_excluidas_doppler=int(np.count_nonzero(any_geo&~permitted.any(axis=0))),
                                                   entregas_esperadas=expected,
                                                   entregas_cp95_inferior=low,entregas_cp95_superior=high,
                                                   pdr_estimado=expected/attempted if model and attempted else None,
                                                   bytes_dia=expected*payload/DAYS if model else None,
                                                   bytes_por_contato=expected*payload/len(episodes) if model and len(episodes) else None,
                                                   bytes_dia_teto=int((viable&selected).sum())*payload/DAYS))
                                if eirp==16 and model and transfer=='absoluta' and budget=='sem_limite_imposto':
                                    lo,hi,a,bounds=episode_bins(index_budget,selected,timing,episodes)
                                    for i,((begin,end),left,right) in enumerate(zip(episodes,lo,hi),1):
                                        vals=[v[right]-v[left] for v in bounds]
                                        pass_link.append(dict(head,contato=i,aos_s=begin,los_s=end,
                                                              tentativas=a[right]-a[left],entregas=vals[0],
                                                              entregas_cp95_inferior=vals[1],entregas_cp95_superior=vals[2],
                                                              bytes_uteis=vals[0]*payload))
    physical=[]
    pick=passes[['cenario','local','satelite','aos_utc','los_utc','duracao_s','elevacao_max_graus',
                 'distancia_min_km','vel_radial_abs_max_km_s','acc_radial_abs_max_km_s2',
                 'tempo_taxa_ge250_s','tempo_taxa_ge275_s','tempo_taxa_ge300_s']]
    for freq in (401.5,868.1,915):
        scale=freq*1e6/C
        block=pick.assign(freq_mhz=freq,doppler_abs_max_hz=pick.vel_radial_abs_max_km_s*scale,
                          taxa_abs_max_hz_s=pick.acc_radial_abs_max_km_s2*scale)
        fspl=20*np.log10(4*np.pi*block.distancia_min_km*scale)
        for eirp,label in POWERS:
            received=eirp+8-6-fspl
            physical.append(block.assign(eirp_dbm=eirp,potencia=label,fspl_min_db=fspl,
                                         potencia_rx_max_dbm=received,margem_max_db=received+137))
    for frame,path in zip((pd.DataFrame(result),pd.DataFrame(pass_link),pd.concat(physical)),paths):
        csv(frame,path)
    return group,'concluído'

def main():
    folder=OUTPUT/'enlace'
    folder.mkdir(exist_ok=True)
    hil=pd.DataFrame(BINS).assign(pdr=PDR,cp95_inferior=LOW,cp95_superior=HIGH)
    csv(hil,OUTPUT/'parte4-hil.csv')
    with ProcessPoolExecutor(max_workers=int(os.getenv('NEWSIM_JOBS','6'))) as pool:
        for item in pool.map(link_job,product(ALT,INC)):
            print(*item,flush=True)
    csv(pd.concat([pd.read_csv(p) for p in sorted(folder.glob('*resumo.csv'))],ignore_index=True),
        OUTPUT/'parte4-resumo.csv')

if __name__=='__main__':
    main()
