"""Algoritmo multi-uplink e telecomando com encaminhamento por satélite."""
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from dataclasses import replace

import numpy as np
import pandas as pd

from modelo import (C,COORDS,DAY,DAYS,END,OUT,SEED,clock,ground,episodes,airtime,gain,loss,write,Link)
from estacoes import (STATIONS,SITES,NETWORKS,TRAFFIC_COLUMNS,opportunity,terminal_traffic,station_union,
                      discharge,q,FULL)
from arquiteturas import select
from multi_uplink import ftp_schedule, LOT

ACTIVE={k:v for k,v in NETWORKS.items() if k in ('E1','E2','E3','E4','E2+Manaus','E2+Santa Maria')}
FREQ_UPLINK_ALT=468.5
REPLICAS=30


def next_window(time,windows,service):
    if not len(windows):
        return np.full(len(time),np.inf)
    cursor=np.searchsorted(windows[:,1],time+service,side='left')
    good=cursor<len(windows)
    result=np.full(len(time),np.inf)
    result[good]=np.maximum(time[good],windows[cursor[good],0])+service
    while good.any():
        misses=np.flatnonzero(good)
        misses=misses[result[misses]>windows[cursor[misses],1]]
        if not len(misses):
            break
        cursor[misses]+=1
        result[misses]=np.inf
        retained=misses[cursor[misses]<len(windows)]
        result[retained]=windows[cursor[retained],0]+service
        good=np.zeros(len(time),dtype=bool)
        good[retained]=True
    return result


def to_central(tx,sat,windows,service):
    out=np.full(len(tx),np.inf)
    for i,w in enumerate(windows):
        ix=sat==i
        out[ix]=next_window(tx[ix],w,service)
    return out


def next_time(schedule,times):
    if not len(schedule):
        return np.full(len(times),np.inf)
    idx=np.searchsorted(schedule,times,side='left')
    return np.where(idx<len(schedule),schedule[np.minimum(idx,len(schedule)-1)],np.inf)


def qfinite(value,threshold):
    return q(value[np.isfinite(value)&(value>=0)],threshold)


def alarm(tx, actual, expected, fault, duration, elapsed):
    stop=fault+duration
    ids=np.argsort(expected,kind='stable')
    detected=[[],[]]
    false=[0,0]
    last_ok=0
    misses=0
    reported=[False,False]
    for i in ids:
        deadline=expected[i]+60
        if deadline>=END:
            continue
        if actual[i]<=deadline:
            last_ok=actual[i]
            misses=0
            reported=[False,False]
            continue
        misses+=1
        for j,extra in enumerate((0,elapsed)):
            if misses<3 or reported[j]:
                continue
            issue=max(deadline,last_ok+extra)
            if issue>=END:
                continue
            if issue>deadline and np.any((actual>last_ok)&(actual<issue)):
                continue
            reported[j]=True
            if fault<=tx[i]<stop:
                detected[j].append(issue-fault)
            else:
                false[j]+=1
    return detected,false


def algorithm(selection):
    name,orbit,profile=selection
    rng=np.random.default_rng(SEED)
    raw=terminal_traffic(orbit,profile,SITES['FAL'],rng)
    a=pd.DataFrame(raw,columns=TRAFFIC_COLUMNS)
    a=a[a.tipo==0].sort_values('tx').reset_index(drop=True)
    t,_,_,_,l,r,_=opportunity(orbit,profile,SITES['FAL'])
    longest=q(np.maximum(0,t[l[1:]]-t[r[:-1]]),.95) if len(l)>1 else 0.
    tx=a.tx.to_numpy()
    expected_ready=a.rx.to_numpy()+airtime(profile,50)
    sat=a.sat.to_numpy()
    frames=a.p.to_numpy()
    rows=[]
    for (label,st),elevation in product(ACTIVE.items(),(10,)):
        w=station_union(orbit,st,elevation)
        expected=to_central(expected_ready,sat,w,80*8/9600)
        down=expected-tx
        down95=qfinite(down,.95)
        extra=(longest if np.isfinite(longest) else 0)+(down95 if np.isfinite(down95) else 0)
        for rep,(fault_type,hours) in product(range(REPLICAS),(('normal',0),('Starlink',1),('Starlink',6),
                                                                ('Starlink',24),('energia',24))):
            rr=np.random.default_rng(SEED+rep+hours*100)
            start=float(rr.uniform(2*DAY,END-(hours+24)*3600)) if hours else np.inf
            stop=start+hours*3600
            generated=np.arange(LOT,END,LOT,dtype=float)
            if fault_type=='energia':
                generated=generated[(generated<start)|(generated>=stop)]
            ftp=ftp_schedule(generated,83700*LOT/DAY,start,stop,
                             (start-1800 if fault_type=='Starlink' else start),fault_type=='energia')
            p=frames.copy()
            p*=np.where(rr.random(int(np.ceil(END/21600)))[(tx//21600).astype(int)]<.15,.5,1)
            if fault_type=='energia':
                p[(tx>=start)&(tx<stop)]=0
            keep=rr.random(len(p))<p
            actual=np.full(len(tx),np.inf)
            live=a[keep].sort_values('rx').reset_index()
            delivery,*_=discharge(live,w,9600,FULL,profile)
            actual[live['index'].to_numpy(dtype=int)]=delivery
            tx_matched=np.searchsorted(tx,generated,side='left')
            inside=tx_matched<len(tx)
            hash_time=np.full(len(generated),np.inf)
            hash_time[inside]=actual[tx_matched[inside]]
            paired=(hash_time<END)&(ftp<END)
            diff=(hash_time[paired]-ftp[paired])/3600
            hit=actual[(tx>=start+600)&(tx<stop)&(actual<END)] if fault_type=='Starlink' else []
            notice=min(hit)-start if len(hit) else np.nan
            use_fault=start if fault_type=='energia' else np.inf
            elapsed,false=alarm(tx,actual,expected,use_fault,hours*3600,extra)
            for idx,rule in enumerate(('3_ausencias','3_ausencias_e_tempo')):
                rows.append(dict(opcao=name,arquitetura=orbit.name,perfil=profile.key,
                                 estacoes=label,replica=rep,semente=SEED+rep+hours*100,
                                 caso=fault_type,falha_h=hours,regra=rule,
                                 hiato_util_p95_h=longest/3600,downlink_p95_previsao_h=down95/3600,
                                 espera_minima_h=extra/3600 if idx else 0,
                                 detectou_starlink=bool(np.isfinite(notice)),
                                 lat_deteccao_starlink_h=notice/3600,
                                 detectou_energia=bool(elapsed[idx]),
                                 lat_deteccao_energia_h=min(elapsed[idx])/3600 if elapsed[idx] else np.nan,
                                 falsos_alarmes=false[idx],lotes=len(generated),pares=int(paired.sum()),
                                 censurados_hash=int((~paired).sum()),
                                 frac_hash_antes_do_ftp=float((hash_time<ftp).mean()),
                                 atraso_hash_menos_ftp_p50_h=q(diff,.5),
                                 atraso_hash_menos_ftp_p95_h=q(diff,.95),
                                 origem='T0 + D2; FTP observado 83,7 kB/dia; fila e PDR de projeto'))
    return rows


def down_profile(profile,power,antenna):
    if profile.id=='P4':
        return Link('CMD_UHF',468.5,12,125000,power,-139,antenna,profile.pol,'semtech')
    return Link('CMD_AU915',923.3,12,500000,power,-132,antenna,profile.pol,'semtech')


def tower_schedule(orbit,profile,cmd):
    t,d,pr,valid,l,r,best=opportunity(orbit,profile,SITES['FAL'])
    index=(l+r-1)//2
    tx=t[index]
    sat=best[index]
    up=pr[sat,index]
    ack_air=airtime(profile,11)
    result={}
    for i,key in enumerate(orbit.sats):
        distance,v,e,a=ground(10,key,COORDS)
        rate=a*cmd.freq*1e6/C
        ds=np.abs(v)*cmd.freq*1e6/C
        margin=cmd.tx+8+gain(e,cmd.ant)-(3 if cmd.ant=='patch' and cmd.pol=='RHCP' else 6)-loss(distance,cmd.freq)-cmd.sens
        threshold=.1*(cmd.bw/2**cmd.sf)**2
        allow=(e>=5)&(margin>=3)&(rate<threshold)&(ds<=cmd.bw*.16)
        rx_delay=airtime(profile,50)+1
        class_a=tx[sat==i]+rx_delay
        ai=np.clip((class_a//10).astype(int),0,len(t)-1)
        pa=.90*up[sat==i]
        ok=allow[ai]
        ai2=np.clip(((class_a+1)//10).astype(int),0,len(t)-1)
        cc=ok|allow[ai2]
        class_b=np.arange(128,END,128)+1
        j=(class_b//10).astype(int)
        pb=allow[j]
        listen=t[allow&(t<END)]
        result[i]={'A':(class_a[cc]+(~ok[cc]),pa[cc]),
                   'B':(class_b[pb],np.full(pb.sum(),.9*.9)),
                   'escuta_orbital':(listen,np.full(len(listen),.9))}
    return result,tx,sat,up,ack_air


def commands(selection):
    label,orbit,profile=selection
    result=[]
    for antenna,power in product(('patch','vertical'),(27,30)):
        cmd=down_profile(profile,power,antenna)
        schedules,t_ack,sat_ack,p_ack,toa_ack=tower_schedule(orbit,profile,cmd)
        command_air=airtime(cmd,11)
        for (key,network),elev in product(ACTIVE.items(),(5,10)):
            windows=station_union(orbit,network,elev)
            for mode in ('A','B','escuta_orbital'):
                for rep in range(REPLICAS):
                    rng=np.random.default_rng(SEED+rep)
                    issue=np.sort(rng.uniform(0,END,100))
                    delivered=np.full(len(issue),np.inf)
                    loaded=np.full(len(issue),np.inf)
                    for i,w in enumerate(windows):
                        ready=next_window(issue,w,1+80*8/9600)
                        schedule,prob=schedules[i][mode]
                        outcome=rng.random(len(prob))<prob
                        finish=next_time(schedule[outcome],ready)+command_air
                        better=finish<delivered
                        loaded[better]=ready[better]
                        delivered[better]=finish[better]
                    ack_rx=to_central(t_ack+toa_ack,sat_ack,windows,1+80*8/9600)
                    qualifies=(rng.random(len(p_ack))<p_ack)&(ack_rx<END)
                    ackable=t_ack[qualifies]
                    ack_idx=np.searchsorted(ackable,delivered+1,side='left')
                    okay=ack_idx<len(ackable)
                    ack=np.full(len(issue),np.inf)
                    rem=np.minimum.accumulate(ack_rx[qualifies][::-1])[::-1]
                    ack[okay]=rem[ack_idx[okay]]
                    done=delivered<END
                    valid_ack=ack<END
                    local=(delivered[done]-issue[done])/3600
                    roundtrip=(ack[valid_ack]-issue[valid_ack])/3600
                    result.append(dict(opcao=label,arquitetura=orbit.name,perfil=profile.key,
                                      modo=mode,estacoes=key,mascara_estacao=elev,replica=rep,
                                      semente=SEED+rep,potencia_dbm=power,antena_torre=antenna,
                                      down_freq_mhz=cmd.freq,down_bw_hz=cmd.bw,down_sens_dbm=cmd.sens,
                                      solicitados=len(issue),entregues=done.sum(),confirmados=valid_ack.sum(),
                                      frac_1h=((delivered-issue<=3600)&done).mean(),
                                      frac_6h=((delivered-issue<=21600)&done).mean(),
                                      frac_24h=((delivered-issue<=86400)&done).mean(),
                                      frac_ack_6h=((ack-issue<=21600)&valid_ack).mean(),
                                      entrega_p50_h=q(local,.5),entrega_p95_h=q(local),entrega_p99_h=q(local,.99),
                                      ack_p50_h=q(roundtrip,.5),ack_p95_h=q(roundtrip),ack_p99_h=q(roundtrip,.99),
                                      espera_a_bordo_p95_h=q((delivered[done]-loaded[done])/3600),
                                      censurados_torre=int((~done).sum()),censurados_ack=int((~valid_ack).sum()),
                                      origem='Comandos individuais em fila, cópia no primeiro contato de cada satélite; 11 B, PDR DL 0,90 hipótese'))
    return result


def main():
    selection=select(pd.read_csv(OUT/'rodada04-arquiteturas.csv'))
    for fn,name in ((algorithm,'algoritmo'),(commands,'telecomando')):
        with ProcessPoolExecutor(max_workers=4) as executor:
            rows=[]
            for chosen,block in zip(selection,executor.map(fn,selection)):
                rows.extend(block)
                print(name,chosen[0],len(block),'concluído',flush=True)
        write(rows,'rodada04-'+name+'.csv')


if __name__=='__main__':
    main()
