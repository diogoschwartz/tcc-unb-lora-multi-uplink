"""Experimento reproduzível de decisão FTP/Starlink e telemetria LoRa."""
from datetime import datetime, timezone
from itertools import product
import json

import numpy as np
import pandas as pd
from skyfield.api import EarthSatellite

from executar import C, COORDS, DAY, OUTPUT, ROOT, TS, TimeGrid, csv, stats, union
from enlace import EDGES, PDR, airtime

SEED=20261127
REPL=30
OUTAGES=(('sem_falha',0),('starlink_1h',1),('starlink_6h',6),('starlink_24h',24),
         ('starlink_72h',72),('energia_24h',24))
FLOWS=(('registros_atuais',13100),('transferencia_atual',83700),('projeto_dados_brutos',207800000),
       ('volume_perceive_projetado',7020000),('telemetria_perceive_projetada',696000))
LOT=1800
FTP=31250
TIMEOUT=600
INTEGRITY_TIMEOUT=6*3600

def series():
    start=datetime(2023,6,1,tzinfo=timezone.utc).timestamp()
    days=15
    grid=TimeGrid(start,days,5)
    raw=json.loads((ROOT.parent/'dados/alfacrux_gp_history.json').read_text())
    sats=[EarthSatellite(r['TLE_LINE1'],r['TLE_LINE2'],'AlfaCrux',TS).model for r in raw]
    sats.sort(key=lambda s:s.jdsatepoch+s.jdsatepochF)
    distance,speed,elevation=grid.ground(sats,COORDS)
    ground=grid.contacts((distance,speed,elevation),(5,))[5]
    receiver=grid.contacts(grid.ground(sats,(-15.7616,-47.874,1030)),(10,))[10]
    gs=union(receiver)
    rate=np.abs(np.gradient(speed,5,edge_order=2))*868.1e6/C

    margin=16+8-6+137-20*np.log10(4*np.pi*distance*868.1e6/C)
    fit=(elevation>=5)&(margin>=0)&(np.abs(speed)*868.1e6/C<=20000)&(rate<275)
    toa=airtime(50,12)
    alfa=[]
    for a,b,*_ in ground:
        idx=np.searchsorted(grid.times,a)
        end=np.searchsorted(grid.times,b-toa)
        candidate=np.flatnonzero(fit[idx:end]&fit[idx+1:end+1])+idx
        if not len(candidate):
            continue
        sample=candidate[0]
        send=grid.times[sample]
        ready=send+toa
        next_contact=gs[gs[:,1]>=ready+10]
        delivery=max(ready,next_contact[0,0])+10 if len(next_contact) else np.inf
        alfa.append((send,delivery,PDR[np.searchsorted(EDGES,rate[sample],side='right')]))
    yield 'AlfaCrux_FAL_LODESTAR', np.asarray(alfa), days, None, None, None
    for minutes,gap,relay in product((5,10),(1.5,3,6,12),(0,1,3)):
        g=gap*3600

        t=np.arange(0,30*DAY,g)+min(30,minutes*60-airtime(50,12))
        yield f'param_{minutes}min_{gap:g}h_relay{relay}h',np.column_stack(
            (t,t+airtime(50,12)+relay*3600,np.full(len(t),540/605))),30,minutes,gap,relay

def ftp_schedule(generation, volume, failure, recovery, degraded, power):
    """Serviço FIFO com interrupção, retomada e capacidade explícita."""
    result=np.empty(len(generation))
    finished=0.
    down=np.isfinite(failure)
    for j,g in enumerate(generation):
        moment=max(g,finished)
        remaining=volume
        if down and moment<degraded:
            served=max(0,degraded-moment)*FTP
            if remaining<=served:
                finished=moment+remaining/FTP
                result[j]=finished
                continue
            remaining-=served
            moment=degraded
        if down and moment<failure and not power:
            served=max(0,failure-moment)*FTP/4
            if remaining<=served:
                finished=moment+remaining/(FTP/4)
                result[j]=finished
                continue
            remaining-=served
            moment=failure
        if down and failure<=moment<recovery:
            moment=recovery
        finished=moment+remaining/FTP
        result[j]=finished
    return result

def first_after(time, lower, upper):
    eligible=time[(time>=lower)&(time<upper)]
    return float(eligible.min()) if len(eligible) else np.nan

def run_case(source, contacts, days, tc, tg, relay, kind, hours, flow, bpd, rep, stream):
    rng=np.random.default_rng(stream)
    horizon=days*DAY
    power=kind.startswith('energia')
    failure=float(rng.uniform(2*DAY,horizon-hours*3600-DAY)) if hours else np.inf
    recovery=failure+hours*3600
    degraded=max(0,failure-1800) if hours and not power else failure
    generated=np.arange(LOT,horizon,LOT,dtype=float)
    if power:
        generated=generated[(generated<failure)|(generated>=recovery)]
    volume=bpd*LOT/DAY
    ftp=ftp_schedule(generated,volume,failure,recovery,degraded,power)
    tx,arrival,p=contacts.T

    p=p.copy()
    if power:
        p[(tx>=failure)&(tx<recovery)]=0

    fading=rng.random(int(np.ceil(horizon/(6*3600))))<.15
    impaired=fading[np.minimum((tx//(6*3600)).astype(int),len(fading)-1)]
    q=p*np.where(impaired,.5,1)
    received=(rng.random(len(q))<q)&(arrival<horizon)
    outage_notice=first_after(arrival[received&(tx>=failure+TIMEOUT)&(tx<recovery)],
                              failure,horizon) if hours and not power else np.nan

    aligned=np.searchsorted(tx,generated,side='left')
    in_range=aligned<len(tx)
    hashes=np.full(len(generated),np.inf)
    hashes[in_range]=np.where(received[aligned[in_range]],arrival[aligned[in_range]],np.inf)
    before=(hashes<ftp)&(hashes<horizon)
    injected=np.flatnonzero(generated<horizon-12*3600)
    corrupt,missing=rng.choice(injected,2,replace=False)
    corrupt_at=max(ftp[corrupt],hashes[corrupt])
    ready=max(generated[missing],recovery if failure<=generated[missing]<recovery else generated[missing])
    missing_at=max(ready+INTEGRITY_TIMEOUT,hashes[missing])
    if hours:
        waiting=(generated<=recovery)&(ftp>recovery)
        backlog=waiting.sum()*volume
        clear=max(0.,float(ftp[waiting].max()-recovery)) if waiting.any() else 0.
    else:
        backlog=clear=0.

    events=np.arange(DAY/2,horizon,DAY)
    if power:
        events=events[(events<failure)|(events>=recovery)]
    event_ftp=ftp_schedule(events,12,failure,recovery,degraded,power)
    event_lora=np.full(len(events),np.inf)
    event_slot=np.searchsorted(tx,events)
    event_possible=event_slot<len(tx)
    allowed_slots=event_slot[event_possible]
    event_lora[event_possible]=np.where(rng.random(len(allowed_slots))<q[allowed_slots],
                                         arrival[allowed_slots]+airtime(12,12),np.inf)
    first_path=np.minimum(event_ftp,event_lora)
    event_latency=(first_path-events)[first_path<horizon]/3600
    a=np.argsort(arrival,kind='stable')
    first_alarm={}
    false={}
    for k in (1,2):
        consecutive=0
        triggered=[]
        for j in a:
            if arrival[j]>=horizon:
                continue
            consecutive=0 if received[j] else consecutive+1
            if consecutive==k:
                triggered.append((arrival[j],tx[j]))
        triggered=np.array(triggered).reshape(-1,2)
        true=(triggered[:,1]>=failure)&(triggered[:,1]<recovery) if power else np.zeros(len(triggered),dtype=bool)
        first_alarm[k]=first_after(triggered[true,0],failure,horizon)-failure if power else np.nan
        false[k]=int((~true).sum())
    return dict(fonte=source,tc_min=tc,tg_h=tg,relay_h=relay,cenario=kind,volume=flow,replica=rep,
                semente=stream,dias=days,falha_inicio_s=failure if hours else None,
                oportunidades=len(tx),lora_recebidos_central=received.sum(),
                notificacao_starlink_h=(outage_notice-failure)/3600 if np.isfinite(outage_notice) else None,
                hashes_antes_arquivo=before.mean(),hashes_entregues_central=np.isfinite(hashes).mean(),
                corrupcao_detectada_h=(corrupt_at-generated[corrupt])/3600 if corrupt_at<horizon else None,
                falta_detectada_h=(missing_at-generated[missing])/3600 if missing_at<horizon else None,
                backlog_retorno_B=backlog,esvaziamento_h=clear/3600,
                ftp_pendentes_no_fim=(ftp>=horizon).sum(),
                atraso_energia_1_h=first_alarm[1]/3600,atraso_energia_2_h=first_alarm[2]/3600,
                falsos_1=false[1],falsos_2=false[2],
                alertas_evento=len(events),alertas_dupla_via=((event_ftp<horizon)&(event_lora<horizon)).sum(),
                alertas_pendentes=(first_path>=horizon).sum(),
                alerta_evento_p50_h=np.median(event_latency) if len(event_latency) else None)

def main():
    rows=[]
    for i,(source,contacts,days,tc,tg,relay) in enumerate(series()):
        for j,(kind,hours) in enumerate(OUTAGES):
            for flow,bpd in FLOWS:
                for rep in range(REPL):
                    stream=SEED+j*1000+rep
                    rows.append(run_case(source,contacts,days,tc,tg,relay,
                                         kind,hours,flow,bpd,rep,stream))
    data=pd.DataFrame(rows)
    csv(data,OUTPUT/'parte5b-replicas.csv')
    groups=['fonte','tc_min','tg_h','relay_h','cenario','volume']
    summary=data.groupby(groups,dropna=False).agg(
        replicas=('replica','size'),frac_falha_starlink_detectada=('notificacao_starlink_h',lambda x:x.notna().mean()),
        latencia_starlink_mediana_h=('notificacao_starlink_h','median'),
        latencia_starlink_p95_condicional_h=('notificacao_starlink_h',lambda x:x.quantile(.95)),
        hash_antes_arquivo=('hashes_antes_arquivo','mean'),hash_entregue=('hashes_entregues_central','mean'),
        frac_corrupcao_detectada=('corrupcao_detectada_h',lambda x:x.notna().mean()),
        frac_falta_detectada=('falta_detectada_h',lambda x:x.notna().mean()),
        atraso_corrupcao_mediano_h=('corrupcao_detectada_h','median'),
        atraso_falta_mediano_h=('falta_detectada_h','median'),backlog_medio_B=('backlog_retorno_B','mean'),
        esvaziamento_medio_h=('esvaziamento_h','mean'),falsos_1_media=('falsos_1','mean'),
        falsos_2_media=('falsos_2','mean'),dupla_via_alerta_media=('alertas_dupla_via','mean'),
        alerta_evento_p50_h=('alerta_evento_p50_h','median'),energia_p50_1_h=('atraso_energia_1_h','median'),
        energia_p50_2_h=('atraso_energia_2_h','median'),ftp_pendentes_medio=('ftp_pendentes_no_fim','mean')
    ).reset_index()
    csv(summary,OUTPUT/'parte5b-metricas.csv')
    curve=summary[(summary.tc_min==5)&(summary.relay_h==1)&(summary.volume=='projeto_dados_brutos')]
    csv(curve,OUTPUT/'parte5b-curva-dados.csv')
    print(f'{len(data)} réplicas de tráfego em {len(summary)} combinações',flush=True)

if __name__=='__main__':
    main()
