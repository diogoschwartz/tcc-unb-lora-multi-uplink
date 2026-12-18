"""Falhas, integridade e telecomando para os finalistas da Rodada 05."""
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from itertools import product

from rede05 import *
import servicos as previous_services
from servicos import next_time, next_window, to_central, q, REPLICAS

RX1={
    'DR0':(8,), 'DR1':(8,9), 'DR2':(8,9,10), 'DR3':(8,9,10,11),
    'DR4':(8,9,10,11,12), 'DR5':(8,9,10,11,12,13),
    'DR6':(9,10,11,12,13), 'DR7':(8,9)
}

def algorithm(selection):
    name,orbit,mode,policy=selection
    previous.airtime=air_app
    previous_services.airtime=air_app
    previous_services.terminal_traffic=partial(terminal_traffic,policy=policy)
    previous_services.opportunity=partial(opportunity,policy=policy)
    rows=previous_services.algorithm((name,orbit,mode))
    for r in rows:
        r.update(calibracao=dap(mode),tx_dBm=policy.power,
                 origem='T0+hash agregado, FTP 83,7 kB/dia em lotes de 30 min. Máscara 10°, FIFO a 9,6 kbit/s. Desvanecimento de hipótese herdado da R04.')
    return rows

def down_modes(uplink):
    if uplink.f==401.5:
        yield 'UHF 468,5 MHz',468.5,12,125000,-141,11,120.
    else:
        sens={sf:RX125[sf]-2+6 for sf in range(7,13)}
        for dr in range(8,14):
            sf=20-dr
            yield f'DR{dr}',923.3,sf,500000,sens[sf],(53,129,242,242,242,242)[dr-8],.1*500000**2/4**sf

def uplink_ack(orbit,mode,policy):
    t,_,p_matrix,_,l,r,best=opportunity(orbit,mode,SITES['FAL'],policy)
    ix=(l+r-1)//2
    sat=best[ix]
    pr=p_matrix[sat,ix]
    return t[ix],sat,pr

def tower_schedules(orbit,uplink,policy,cmode,power,antenna,ack,dl_probability):
    dr,f,sf,bw,sens,application_limit,limit=cmode
    tx,sat,up=ack
    t=clock().times
    command=Mode('down',f,sf,bw,sens,dr,None,None)
    toa_cmd=toa(command,24)
    masks=[]
    for key in orbit.sats:
        d,v,e,a=ground(10,key,COORDS)
        scale=f*1e6/C
        p_loss=3 if antenna=='patch' and policy.pol=='RHCP' else 6
        mar=power+gain(e,antenna,policy.cut)-p_loss-loss(d,f)-sens
        mask=(e>=10)&(mar>=3)&(a*scale<limit)&(np.abs(v)*scale<=bw/4)&(t<END)
        masks.append(mask)
    sats={}

    if dr.startswith('DR'):
        rx1_enabled=int(dr[2:]) in RX1.get(uplink.dr,())
        rx2_enabled=dr=='DR8'
        if not uplink.dr.startswith('DR'):
            rx1_enabled=True
    else:
        rx1_enabled=rx2_enabled=True
    for i,mask in enumerate(masks):
        rx1=tx[sat==i]+toa(uplink,63)+1
        j=np.floor(rx1/10).astype(int)
        j2=np.floor((rx1+1)/10).astype(int)
        can1=mask[j]&rx1_enabled
        can2=mask[j2]&rx2_enabled
        both=can1|can2
        selected=rx1[both]+(~can1[both])
        selected_probability=up[sat==i][both]*dl_probability
        b=np.arange(128.,END,128)+1
        b=b[mask[(b//10).astype(int)]]
        listening=t[mask]
        sats[i]={'A':(selected,selected_probability),
                 'B':(b,np.full(len(b),dl_probability)),
                 'escuta_orbital':(listening,np.full(len(listening),dl_probability))}
    return sats,toa_cmd

def commands(selection):
    label,orbit,uplink,policy=selection
    ack=uplink_ack(orbit,uplink,policy)
    ta,sa,pa=ack
    rate=9600
    service=1+80*8/rate
    station_sets={(name,elev):station_union(orbit,n,elev)
                  for (name,n),elev in product(NETWORKS.items(),(5,10))}
    ack_service=toa(uplink,24)
    ack_times={k:to_central(ta+ack_service,sa,w,service) for k,w in station_sets.items()}
    batches=[]
    for rep in range(REPLICAS):
        rr=np.random.default_rng(SEED+rep)
        batches.append(np.sort(rr.uniform(0,END,100)))
    request=np.asarray(batches).reshape(-1)
    readiness={k:[next_window(request,w,service).reshape(REPLICAS,-1) for w in ws] for k,ws in station_sets.items()}
    rows=[]
    pooled=[]
    for cmode,power,ant in product(tuple(down_modes(uplink)),(27.,29.2),('patch','vertical')):
        dr,f,sf,bw,sens,limit,rate_cut=cmode
        for reliability in (1.,.9) if ant=='patch' else (1.,):
            sched,air=tower_schedules(orbit,uplink,policy,cmode,power,ant,ack,reliability)
            for reception in ('A','B','escuta_orbital'):
                schedules=[sched[i][reception] for i in range(len(orbit.sats))]
                outcomes={k:[] for k in station_sets}
                for rep,issue in enumerate(batches):
                    rng=np.random.default_rng(SEED+rep)

                    observed=[t[rng.random(len(p))<p] for t,p in schedules]
                    reply=rng.random(len(pa))<pa
                    for (stations,elev),batch in readiness.items():
                        delivered=np.full(len(issue),np.inf)
                        loaded=np.full(len(issue),np.inf)
                        for j,ready in enumerate(batch):
                            ready=ready[rep]
                            finish=next_time(observed[j],ready)+air
                            best=finish<delivered
                            delivered[best]=finish[best]
                            loaded[best]=ready[best]
                        returned=ack_times[(stations,elev)]
                        ok=reply&(returned<END)
                        confirmation=np.full(len(issue),np.inf)
                        where=np.searchsorted(ta[ok],delivered+1)
                        valid=where<ok.sum()
                        if ok.any():
                            confirmation[valid]=np.minimum.accumulate(returned[ok][::-1])[::-1][where[valid]]
                        done=delivered<END
                        confirmed=confirmation<END
                        elapsed=(delivered-issue)/3600
                        elapsed_ack=(confirmation-issue)/3600
                        local=elapsed[done]
                        rt=elapsed_ack[confirmed]
                        outcomes[(stations,elev)].append((np.where(done,elapsed,np.inf),
                                                            np.where(confirmed,elapsed_ack,np.inf)))
                        rows.append(dict(opcao=label,arquitetura=orbit.name,perfil=uplink.key,
                                         calibracao=dap(uplink),dr_down=dr,sf_down=sf,frequencia_down_MHz=f,
                                         bw_down_Hz=bw,rx_down_dBm=sens,limite_doppler_Hz_s=rate_cut,
                                         max_aplicacao_B=limit,comando_aplicacao_B=11,airtime_down_s=air,
                                         estacoes=stations,mascara_estacao=elev,modo=reception,replica=rep,
                                         eirp_down_dBm=power,antena_torre=ant,p_condicional_down=reliability,
                                         semente=SEED+rep,solicitados=len(issue),entregues=int(done.sum()),
                                         confirmados=int(confirmed.sum()),entrega_p50_h=q(local,.5),
                                         entrega_p95_h=q(local),entrega_p99_h=q(local,.99),
                                         ack_p50_h=q(rt,.5),ack_p95_h=q(rt),ack_p99_h=q(rt,.99),
                                         censurados_torre=int((~done).sum()),censurados_ack=int((~confirmed).sum()),
                                         frac_1h=(elapsed<=1).mean(),frac_6h=(elapsed<=6).mean(),
                                         frac_24h=(elapsed<=24).mean(),frac_ack_6h=(elapsed_ack<=6).mean(),
                                         espera_a_bordo_p95_h=q((delivered[done]-loaded[done])/3600),
                                         origem='Fila para comando isolado, ACK na próxima subida válida. Classes B e escuta sincronizadas; PDR down é hipótese física.'))
                for (stations,elev),blocks in outcomes.items():
                    local=np.concatenate([a for a,_ in blocks])
                    ack_time=np.concatenate([a for _,a in blocks])
                    l=local[np.isfinite(local)&(local<END/3600)]
                    a=ack_time[np.isfinite(ack_time)&(ack_time<END/3600)]
                    pooled.append(dict(opcao=label,arquitetura=orbit.name,perfil=uplink.key,
                                       calibracao=dap(uplink),dr_down=dr,frequencia_down_MHz=f,
                                       eirp_down_dBm=power,antena_torre=ant,p_condicional_down=reliability,
                                       modo=reception,estacoes=stations,mascara_estacao=elev,
                                       solicitados=len(local),entregues=len(l),confirmados=len(a),
                                       entrega_p50_h=q(l,.5),entrega_p95_h=q(l),ack_p50_h=q(a,.5),ack_p95_h=q(a),
                                       frac_6h=(local<=6).mean(),frac_ack_6h=(ack_time<=6).mean()))
    return rows,pooled

def main():
    import sys
    task=sys.argv[1]
    fn={'algoritmo':algorithm,'telecomando':commands}[task]
    options=selections()
    with ProcessPoolExecutor(min(len(options),NWORK)) as exe:
        rows=[]
        summary=[]
        for sel,result in zip(options,exe.map(fn,options)):
            if task=='telecomando':
                result,aggregated=result
                summary.extend(aggregated)
            rows.extend(result)
            print(f'{task} — {sel[0]}, {len(result)} linhas',flush=True)
    write(rows,f'rodada05-{task}.csv')
    if summary:
        write(summary,'rodada05-telecomando-resumo.csv')

if __name__=='__main__':
    main()
