"""Cobertura nacional, trafego e descarga FIFO com o modelo de enlace da rodada 5."""
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from itertools import combinations
import json

from grade import *
import estacoes as previous
import rede as receiver
from estacoes import STATIONS, NETWORKS, SAMPLE5, AMAZON, TRAFFIC_COLUMNS, SITES, station_windows, station_union

RATE_DL=(9600,25000,1_000_000)
BUFFERS=(1,8,64)
TYPES={'T0':(0,0),'T1 D2':(1800,16),'T1 D3':(1800,32),'T2':(3600,30)}


def selections():
    orbs={o.name:o for o in architectures()}
    table=pd.read_csv(OUT/'rodada05-arquiteturas.csv')
    base=table[(table.cenario=='nominal')&(table.estrategia=='fixo')&(table.contatos>0)]
    ranked=base.sort_values(['maior_hiato_h','min_uteis_dia','alt_km'],ascending=[True,False,True])
    three=ranked[ranked.arquitetura.str.startswith('SSO500_N3')]
    band=three[three.modulacao=='UHF401_SF10_BW125'].iloc[0].arquitetura
    o3=three[three.modulacao=='AU915_SF12_BW125'].iloc[0].arquitetura
    demo=ranked[(ranked.arquitetura.isin(('SSO500_N1P1','SSO550_N1P1')))&
                (ranked.modulacao=='AU915_SF12_BW125')].iloc[0].arquitetura
    six=ranked[ranked.arquitetura.str.startswith('SSO500_N6')&
               (ranked.modulacao=='AU915_SF12_BW125')].iloc[0].arquitetura
    lac=table[(table.cenario=='LS300_19dBm')&table.arquitetura.str.startswith('SSO500_N3')&
              (table.modulacao=='LoRa915_SF12_BW500')].sort_values(['maior_hiato_h','min_uteis_dia'],
                                                                  ascending=[True,False]).iloc[0].arquitetura
    settings=(
        ('demonstrador',demo,'AU915_SF12_BW125',22),
        ('crescimento',o3,'AU915_SF12_BW125',22),
        ('seis SSO',six,'AU915_SF12_BW125',22),
        ('401 licenciado',band,'UHF401_SF10_BW125',22),
        ('teto regional','REG12','AU915_SF11_BW125',22),
        ('terminal tipo Lacuna',lac,'LoRa915_SF12_BW500',19.1),
        ('terminal DR7 condicional',o3,'LRFHSS_DR7_CR13',22),
    )
    return [(label,orbs[orbit],BY[mode],replace(nominal(BY[mode]),power=power)) for label,orbit,mode,power in settings]


@lru_cache(maxsize=3)
def sparse_opportunity(orbit,mode,policy,identifier):
    packed=synthetic(orbit,site_coords(SITES[identifier]))
    valid,pr,*_=link_state(mode,policy,packed)
    probability,best=collapse(packed,pr)
    return packed,probability,best


def opportunity(orbit,mode,site,policy=None):
    p=policy if policy is not None else nominal(mode)
    (ix,args,_),pr,best=sparse_opportunity(orbit,mode,p,site['id'])
    t=clock().times
    d=np.full((len(orbit.sats),len(t)),np.inf)
    odds=np.zeros_like(d)
    sats=np.zeros(len(t),int)
    d[:,ix]=args[:,0,:]
    odds[best,ix]=pr
    sats[ix]=best
    w=runs(ix[pr>0],10)
    l,r=(w/10).astype(int).T
    return t,d,odds,odds>0,l,r,sats


def terminal_traffic(orbit,mode,site,rng,traffic='T1 D2',policy=None,baseline_windows=False):
    policy=policy if policy is not None else nominal(mode)
    (ix,args,step),pr,best=sparse_opportunity(orbit,mode,policy,site['id'])
    w=runs(ix[pr>0],step)
    source='b' if baseline_windows else traffic
    interval,bytes_per_record=TYPES['T0' if source=='b' else source]
    cursor=float(interval)
    limit=50
    output=[]
    for a,b in w:
        slots=np.searchsorted(ix,np.array([a,b])/step)
        lo,hi=slots
        k=int(rng.integers(lo,max(lo+1,lo+(hi-lo)//3)))
        sat=best[k]
        frame_air=toa(mode,63)
        tx=ix[k]*step+rng.uniform(0,min(2,step-frame_air))
        rx=tx+args[sat,0,k]/C
        output.append((site['id'],tx,rx,sat,limit,pr[k],a,b,0))
        if not interval:
            continue
        tx+=frame_air+1
        while cursor<=tx and tx+frame_air<=b:
            slot=np.searchsorted(ix,int(tx//step))
            if slot==len(ix) or ix[slot]!=int(tx//step) or pr[slot]<=0:
                break
            sat=best[slot]
            count=min(limit//bytes_per_record,int((tx-cursor)/interval)+1)
            if b-tx<frame_air:
                break
            rx=tx+args[sat,0,slot]/C
            output.append((site['id'],tx,rx,sat,count*bytes_per_record,pr[slot],cursor,b,1))
            cursor+=count*interval
            tx+=frame_air+1
    return output


def air_app(mode,b):
    return toa(mode,b+13)


def receive(data,profile):
    rng=np.random.default_rng(SEED)
    if profile.fhss:
        alive=np.ones(len(data),bool)
    else:
        receiver.AIR=toa(profile,63)
        alive,_,available=receiver.interference(data.rx.to_numpy(),np.full(len(data),-130.),
                                                rng.integers(0,3,len(data)),data.sat.to_numpy())
        alive &= available
    keep=alive&(rng.random(len(data))<data.p.to_numpy())
    return data[keep].sort_values('rx').reset_index(drop=True)


def coverage_job(orbit):
    modes=tuple(m for m in MODES if m.f!=868.1)
    results=[]
    for site in BRAZIL:
        step=10 if site['id']=='FAL' else 30
        packed=synthetic(orbit,site_coords(site),step)
        geom=episode_index(packed)
        common=dict(**arch_info(orbit),local=site['id'],nome=site['name'],
                    amazonia=site['id'] in AMAZON,geo_contatos=len(geom[10]),passo_s=step)
        nominal_probs={}
        for m in modes:
            opts=[('nominal',nominal(m))]
            if m.bw==500000:
                opts.append(('LS300_19dBm',replace(nominal(m),power=19.1)))
            for case,policy in opts:
                sats_p=link_state(m,policy,packed)[1]
                p,_=collapse(packed,sats_p)
                windows=runs(packed[0][p>0],step)
                if case=='nominal':
                    nominal_probs[m.key]=sats_p
                results.append(dict(common,modulacao=m.key,cenario=case,dr=m.dr,tx_dBm=policy.power,
                                    calibracao=dap(m),**stats(windows)))
        for label,variants in GROUPS:
            p,_,_=adaptive(packed,variants,nominal_probs)
            windows=runs(packed[0][p>0],step)
            results.append(dict(common,modulacao=label,cenario='nominal',tx_dBm=22,
                                calibracao='HIL apenas SF12/125; demais SF são teto',**stats(windows)))
    return results


def net_job(selection):
    label,orbit,mode,policy=selection
    previous.airtime=air_app
    base=dict(opcao=label,arquitetura=orbit.name,perfil=mode.key,calibracao=dap(mode),tx_dBm=policy.power)
    configs={(name,elev):station_union(orbit,network,elev)
             for (name,network),elev in product(NETWORKS.items(),(5,10))}
    coords_stations=tuple(STATIONS)
    groups=[subset for n in range(1,len(coords_stations)+1)
            for subset in combinations(coords_stations,n)]
    us=[station_union(orbit,s,10) for s in groups]
    station_rows=[]
    memory_rows=[]
    sensitivity=[]
    minimum=[]
    event_audit=[]
    for traffic in TYPES:
        raw=[]
        for index,site in enumerate(BRAZIL):
            raw.extend(terminal_traffic(orbit,mode,site,np.random.default_rng(SEED+index),traffic,policy))
        events=pd.DataFrame(raw,columns=TRAFFIC_COLUMNS).astype({'bytes':int,'sat':int,'tipo':int})
        for terminals in (5,41):
            sel=events if terminals==41 else events[events.local.isin(SAMPLE5)]
            sel=sel.sort_values('tx').reset_index(drop=True)
            actual=receive(sel,mode)
            info=dict(base,trafego=traffic)
            all_origins=np.arange(len(sel))
            areas={'todos':all_origins,'FAL':np.flatnonzero(sel.local.eq('FAL')),'Amazônia':np.flatnonzero(sel.local.isin(AMAZON))}
            audit={g:dict(quadros_up_tentados=len(i),bytes_up_tentados=int(sel.iloc[i].bytes.sum())) for g,i in areas.items()}
            for (name,elev),windows in configs.items():
                for rate,mb in product(RATE_DL,BUFFERS):
                    arrival,drop,buffer,cap,_=previous.discharge(actual,windows,rate,mb*10**6,mode)
                    tt=previous.metrics(actual,arrival,drop,name,info,windows,cap,mb*10**6,elev,rate,terminals)
                    for v in tt:
                        v.update(audit[v['grupo']])
                        if v['grupo']=='FAL':
                            area=actual.local.eq('FAL')
                        elif v['grupo']=='Amazônia':
                            area=actual.local.isin(AMAZON)
                        else:
                            area=np.ones(len(actual),dtype=bool)
                        delivered=area&np.isfinite(arrival)
                        end_to_end=(arrival[delivered]-actual.geracao.to_numpy()[delivered])/3600
                        v['p50_desde_geracao_h']=previous.q(end_to_end,.50)
                        v['p95_desde_geracao_h']=previous.q(end_to_end,.95)
                        v.update(origem='Fila FIFO por satélite, 80% de cada contato; P95 condicional à entrega')
                    station_rows.extend(tt)
                    for buf in buffer:
                        sat=orbit.sats[buf['sat']]
                        period=2*np.pi*np.sqrt((6378.135+sat[0])**3/398600.8)/DAY
                        memory_rows.append(dict(info,estacoes=name,mascara_down_deg=elev,taxa_util_bps=rate,
                                                terminais=terminals,buffer_MB=mb,recebidos_B_dia=buf['recebidos_B']/DAYS,
                                                bytes_por_orbita=buf['recebidos_B']*period/DAYS,**buf))
            event_audit.append(dict(info,terminais=terminals,tentados=len(sel),recebidos=len(actual),
                                    bytes_tentados=int(sel.bytes.sum()),bytes_recebidos=int(actual.bytes.sum())))
            if terminals!=41 or traffic!='T1 D2':
                continue
            for network,windows in zip(groups,us):
                arrival,drop,buffer,cap,_=previous.discharge(actual,windows,9600,10**6,mode)
                name='+'.join(network)
                _,fal,am=previous.metrics(actual,arrival,drop,name,info,windows,cap,10**6,10,9600,41)
                sensitivity.append(dict(info,n_estacoes=len(network),estacoes=name,
                                       fal_p95_h=fal['p95_h'],amazonia_p95_h=am['p95_h'],
                                       fal_total=fal['recebidos'],amazonia_total=am['recebidos'],
                                       fal_fracao_entregue=fal['entregues']/max(1,fal['recebidos']),
                                       amazonia_fracao_entregue=am['entregues']/max(1,am['recebidos']),
                                       memoria_max_B=max((s['ocupado_max_B'] for s in buffer),default=0)))
            for goal in (1,3,6,12):
                candidates=[x for x in sensitivity if max(x['fal_p95_h'],x['amazonia_p95_h'])<=goal
                            and min(x['fal_fracao_entregue'],x['amazonia_fracao_entregue'])>=.95]
                best=min(candidates,key=lambda x:(x['n_estacoes'],max(x['fal_p95_h'],x['amazonia_p95_h']))) if candidates else {}
                minimum.append(dict(info,meta_h=goal,criterio='95% dos quadros coletados, simultâneo na FAL e Amazônia',
                                    **{k:best.get(k) for k in ('n_estacoes','estacoes','fal_p95_h','amazonia_p95_h')}))
    return station_rows,memory_rows,sensitivity,minimum,event_audit


def run_networks():
    names=('estacoes','memoria','estacoes-subconjuntos','estacoes-minimo','tráfego')
    final=[[] for _ in names]
    chosen=selections()
    write([dict(opcao=name,**arch_info(o),modulacao=m.key,calibracao=dap(m),**asdict(p)) for name,o,m,p in chosen],
          'rodada05-selecao.csv')
    with ProcessPoolExecutor(min(NWORK,len(chosen))) as exe:
        for sel,values in zip(chosen,exe.map(net_job,chosen)):
            for rows,partial in zip(final,values):
                rows.extend(partial)
            print(f'Rede concluída — {sel[0]}',flush=True)
    for name,rows in zip(names,final):
        write(rows,f'rodada05-{name}.csv')


def run_coverage():
    orbs=list(architectures())
    result=[]
    with ProcessPoolExecutor(NWORK) as exe:
        for n,rows in enumerate(exe.map(coverage_job,orbs,chunksize=1),1):
            result.extend(rows)
            if n%10==0 or n==len(orbs):
                print(f'Cobertura brasileira {n}/{len(orbs)}',flush=True)
    write(result,'rodada05-cobertura-brasil.csv')
    summary=[]
    df=pd.DataFrame(result)
    for (o,m,case),v in df.groupby(['arquitetura','modulacao','cenario'],sort=False):
        hits=v.contatos>0
        summary.append(dict(arquitetura=o,modulacao=m,cenario=case,dr=v.iloc[0].get('dr'),calibracao=v.iloc[0].calibracao,
                            br_cobertos=int(hits.sum()),br_total=len(v),
                            amazonia_cobertos=int((hits&v.amazonia).sum()),
                            **{f'br_hiato_ate_{h}h':int((hits&(v.maior_hiato_h<=h)).sum()) for h in (2,4,6,12)},
                            br_fora='|'.join(v.loc[~hits,'local'])))
    write(summary,'rodada05-cobertura-brasil-resumo.csv')


if __name__=='__main__':
    import sys
    target=sys.argv[1] if len(sys.argv)>1 else 'rede'
    {'rede':run_networks,'cobertura':run_coverage}[target]()
