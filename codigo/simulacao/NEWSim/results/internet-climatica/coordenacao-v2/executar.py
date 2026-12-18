"""Orquestra a matriz, as rajadas e a ampliação da rede no Cerrado."""
from concurrent.futures import ProcessPoolExecutor
from itertools import product
import argparse
import json
import os

import numpy as np
import pandas as pd

from motor import *
from simulacao import opportunity, SYS, SITES, COORDS

NREP=3
CAUSES=['geometria',*LOSS_NAMES]
POLICIES=('PT','PF','PTF')
OUTPUT=('cenarios','perdas','intervalos','sessoes','avisos','recuperacao','rajadas','aproveitamento','escala','concessoes','janelas_escala')
EMPTY=pd.DataFrame(columns=['tx','node','channel','slot','session'])

def q(values,frac):
    return float(np.quantile(values,frac)) if len(values) else np.nan

def block_interval(days,yes,baseline=None):
    a=np.bincount(days,weights=yes if baseline is None else yes-baseline,minlength=30)
    b=np.bincount(days,minlength=30)
    count=BOOT@b
    draws=100*(BOOT@a)[count>0]/count[count>0]
    return q(draws,.025),q(draws,.975)

def assess(inp,meta,towers,sensors,seed,ncalls,count,listen=None,details=None,reference=None,include_nodes=True):
    payload=meta['payload_B']
    outcome,causes,first,collide,duplicates=evaluate(inp,towers,sensors,seed,payload,meta['freq_MHz'],
                                      meta['SF_sensor'],meta['protecao'])
    mp=inp.towers
    nt=len(towers)
    yes_t=np.zeros(len(mp),bool)
    cause_t=np.full(len(mp),-2)
    col_t=np.zeros(len(mp),bool)
    ids=towers.orig.to_numpy(dtype=int)
    yes_t[ids]=outcome[:nt]
    cause_t[ids]=causes[:nt]
    col_t[ids]=collide[:nt]
    health=mp.tipo.eq(0).to_numpy()
    fal=mp.local.eq('FAL').to_numpy()
    d=np.minimum(29,(mp.tx.to_numpy()/DAY).astype(int))
    by_scope=[]
    for scope,k in [('FAL',health&fal),('rede',health)]:
        n=k.sum()
        lo,hi=block_interval(d[k],yes_t[k].astype(int))
        delta=(yes_t[k].mean()-reference[k].mean())*100 if reference is not None else np.nan
        delta_lo,delta_hi=block_interval(d[k],yes_t[k].astype(int),reference[k].astype(int)) if reference is not None else (np.nan,np.nan)
        pc=100*yes_t[k].mean()
        reasons={'sem_vaga':int(((cause_t==-2)&k).sum())}
        reasons.update({name:int(((cause_t==i-1)&k).sum()) for i,name in enumerate(CAUSES)})
        assert sum(reasons.values())==n,(scope,n,reasons)
        by_scope.append(dict(meta,grupo=scope,previstos=int(n),entregues=int(yes_t[k].sum()),entrega_pct=pc,
                             IC95_min=lo,IC95_max=hi,delta_vs_sem_sensores_pp=delta,
                             delta_IC95_min=delta_lo,delta_IC95_max=delta_hi,
                             colisao_observada=int((col_t&k).sum()),**reasons))
    n=len(inp.sensors)
    good=outcome[nt:]
    ages=first[nt:][good]
    nodes=sensors.node.to_numpy(dtype=int)[good]
    weights=np.bincount(nodes,minlength=n)
    intervals=[]
    stat=[]
    windows={h:np.zeros(n,int) for h in (6,12,24)}
    rx_sec=listen.set_index('node').reindex(np.arange(n),fill_value=0) if listen is not None else pd.DataFrame(
        {'aviso_s':np.zeros(n),'recuperacao_s':np.zeros(n)})
    for i in range(n):
        tt=np.sort(ages[nodes==i])
        gaps=np.diff(tt)/3600
        intervals.extend(gaps)
        coverage={}
        for h,a in windows.items():
            a[i]=len(np.unique((tt//(h*3600)).astype(int)))
            coverage[f'fracao_janelas_{h}h']=a[i]/(30*24/h)
        if include_nodes:
            stat.append(dict(meta,node=i,id_cadastro=int(inp.sensors.id.iloc[i]),recebidas=len(tt),
                         intervalo_p50_h=q(gaps,.5),intervalo_p95_h=q(gaps,.95),
                         maior_intervalo_incl_bordas_h=float(np.diff(np.r_[0,tt,END]).max()/3600),
                         aviso_s_dia=rx_sec.aviso_s.iloc[i]/30,recuperacao_s_dia=rx_sec.recuperacao_s.iloc[i]/30,
                         **coverage))
    old=mp.tx.to_numpy()[ids]
    shift=towers.tx.to_numpy()-old
    mode=BY['AU915_SF12_BW125'] if meta['SF_sensor']==12 else BY['UHF401_SF10_BW125']
    air=toa(mode,payload+13)
    data=dict(meta,quantidade_torres=inp.ntowers,populacao=n,health_FAL_pct=by_scope[0]['entrega_pct'],
              health_rede_pct=by_scope[1]['entrega_pct'],colisoes_torre=int(col_t.sum()),
              colisao_health_FAL=by_scope[0]['colisao_observada'],
              queda_FAL_pp=by_scope[0]['delta_vs_sem_sensores_pp'],chamadas_atribuidas=ncalls,geradas=count,
              tentativas=len(sensors),sensor_recebidas=int(good.sum()),sensor_pct_chamada=100*good.sum()/max(1,ncalls),
              sensor_pct_gerada=100*good.sum()/max(1,count),sensor_pct_tentativa=100*good.sum()/max(1,len(sensors)),
              sensor_recebidas_dia=good.sum()/30,sensores_distintos_entregaram=(weights>0).sum(),
              sensor_intervalo_p50_h=q(intervals,.5),sensor_intervalo_p95_h=q(intervals,.95),
              sensor_intervalo_max_h=max(intervals,default=np.nan),
              aviso_s_dia=rx_sec.aviso_s.mean()/30,recuperacao_s_dia=rx_sec.recuperacao_s.mean()/30,
              tx_s_dia=len(sensors)*air/n/30,
              torre_espera_p50_s=q(shift,.5),torre_espera_p95_s=q(shift,.95),torre_sem_vaga=int(len(mp)-nt),
              sensores_colisao=int(collide[nt:].sum()),duplicatas_sensor=int(duplicates[nt:].sum()-good.sum()),
              **{f'pct_sensor_{h}h':100*a.sum()/n/(30*24/h) for h,a in windows.items()},**{k:v for k,v in (details or {}).items() if k!='geradas'})
    assert duplicates[nt:].sum()>=good.sum()
    return data,by_scope,stat,yes_t,(good,first[nt:],yes_t,col_t)

def meta(inp,nativa,policy,protection,rep,**kw):
    return dict(orbita=inp.name,n=inp.ntowers,populacao=len(inp.sensors),nativa=nativa,politica=policy,
                protecao=protection,replica=rep,seed=SEED+7919*rep,ppm=kw.get('ppm',0),rec=kw.get('rec','B'),
                payload_B=kw.get('payload',7),freq_MHz=kw.get('freq',915),SF_sensor=kw.get('sf',12),
                variante=kw.get('variante','principal'),
                calibracao=('HIL 868,1 MHz transferido a 915 MHz' if kw.get('freq',915)==915 and kw.get('sf',12)==12
                            else 'sem calibração HIL'))

def append_case(out,result):
    data,scope,nodes,ref,signals=result
    assert data['populacao']>0
    out['cenarios'].append(data)
    out['perdas'].extend(scope)
    out['intervalos'].extend(nodes)
    return ref,signals

def setup(inp,p,contested=6,sens=-132):
    a,b=network_schedule(inp,p,contested,sens)
    return a,b

def rounds(job):
    name,pop,nt,native,stage,winner=job
    inp=Inputs(name,pop,nt,native)
    output={k:[] for k in OUTPUT}
    t={k:tower_slots(inp,k) for k in ('R0',*POLICIES)}
    ref={}
    for p in t:
        key=meta(inp,native,'R0' if p=='R0' else 'R1',p,0)
        res=assess(inp,key,t[p],EMPTY,SEED,0,0,include_nodes=False)
        ref[p]=append_case(output,res)[0]
    if stage=='controle':
        a,b=setup(inp,winner)
        check_group_opportunities(inp,output,a)
        for sens in (-132,-134):
            allowed=tower_downlink(inp,sens)
            for k in ('prioridade',) if inp.ntowers==10 else ('fixa','convocada'):
                tw=tower_slots(inp,winner,k,heard=allowed)
                ref_control=assess(inp,meta(inp,native,'R1',winner,0),tw,EMPTY,SEED,0,0,include_nodes=False)[3]
                for rep in range(NREP):
                    seed=SEED+7919*rep
                    env,(li,_),st=coordinated(inp,a,b,'S2',seed,20)
                    tag=meta(inp,native,k,winner,rep,variante='aviso_fisico_torre')
                    tag['sens_beacon_torre_dBm']=sens
                    outcome=assess(inp,tag,tw,env,seed,len(b),st['geradas'],li,st,ref_control,False)
                    append_case(output,outcome)

        output['cenarios']=[r for r in output['cenarios'] if r['variante']=='aviso_fisico_torre']
        output['perdas']=[r for r in output['perdas'] if r['variante']=='aviso_fisico_torre']
        return output
    if stage=='escala':
        a,b=setup(inp,winner)
        compare_scale(inp,output,a,b,t,winner)
        return output
    ss={p:setup(inp,p) for p in POLICIES}
    for rep in range(NREP):
        seed=SEED+7919*rep
        for p,(s,c) in ss.items():
            tx,details,state_=coordinated(inp,s,c,'S2',seed,50)
            li,rec=details
            m=meta(inp,native,'S2',p,rep,ppm=50,variante='protecao')
            append_case(output,assess(inp,m,t[p],tx,seed,len(c),state_['geradas'],li,state_,ref[p],False))
    if stage=='protecao':
        return output
    a,b=ss[winner]
    generated=[]
    runs=[]
    for rep in range(NREP):
        seed=SEED+7919*rep
        tx,details,summary=coordinated(inp,a,b,'S2',seed,20)
        generated.append(summary['geradas'])
        runs.append((tx,details,summary))
    match=min(1,np.mean(generated)/len(inp.w))
    assert 0<=match<=1
    for rep in range(NREP):
        seed=SEED+7919*rep
        for pol,p,protection in [('R2',match,'R0'),('R2',.05,'R0'),('S0',match,winner),('S0',.05,winner)]:
            tx,ngen=random_nodes(inp,seed,p,protection)
            append_case(output,assess(inp,meta(inp,native,pol,protection,rep,variante='p=5%' if p==.05 else 'pareado'),
                t[protection],tx,seed,ngen,ngen,details=dict(p_solicitado=p),reference=ref[protection],include_nodes=True))
        for pol,ppm,recovery,payload,freq,sf,sensitivity in scenarios(pop,native,name):
            schedule,assign=ss[winner] if sensitivity==-132 else setup(inp,winner,sens=sensitivity)
            if pol=='S2' and ppm==20 and recovery=='B' and payload==7 and freq==915 and sensitivity==-132:
                tx,de,st=runs[rep]
            else:
                tx,de,st=coordinated(inp,schedule,assign,pol,seed,ppm,recovery,payload)
            li,rec=de
            variant='principal' if (pcm:=(ppm==20 and recovery=='B' and payload==7 and freq==915 and sensitivity==-132)) else 'sensibilidade'
            k=meta(inp,native,pol,winner,rep,ppm=ppm,rec=recovery,payload=payload,freq=freq,sf=sf,variante=variant)
            k['sens_beacon_dBm']=sensitivity
            result=assess(inp,k,t[winner],tx,seed,len(assign),st['geradas'],li,st,ref[winner],pcm and freq==915)
            good=append_case(output,result)[1][0]
            if rep==0 and variant=='principal':
                sload=tx.assign(done=good).groupby('session').agg(tentativas=('done','size'),entregues=('done','sum'))
                f=a['table'].join(sload,on='session')
                f[['tentativas','entregues']]=f[['tentativas','entregues']].fillna(0).astype(int)
                f=f.assign(**k)
                output['sessoes'].extend(f.to_dict('records'))
                output['aproveitamento'].append(dict(k,visibilidade_sat_min=a['visible'],sessao_sat_min=a['used'],
                                                      ociosos_sat_min=a['visible']-a['used'],
                                                      tentativas_sessao_media=f.tentativas.mean(),
                                                      tentativas_sessao_max=f.tentativas.max(),
                                                      capacidade=a['capacity']))
                if pol=='S2':
                    for row in a['table'].itertuples():
                        for i,ls in enumerate(BEACON_STARTS,1):
                            output['avisos'].append(dict(k,sessao=row.session,sat=row.sat,grupo=row.grupo,repeticao=i,
                                                envio_s=row.t+row.sat*4+ls,proximo_1_s=row.proximo_1_s,proximo_2_s=row.proximo_2_s))
            if pol=='S2' and (variant=='principal' or recovery!='B') and len(rec):
                output['recuperacao'].extend(rec.assign(**k).to_dict('records'))
    if name=='crescimento' and pop==3000 and not native:
        alerts(inp,output,t[winner],winner)
    if name=='crescimento' and pop==100:
        nats=pd.read_csv(DATA/'sensores-com-estratos.csv').query('realizacao==1').set_index('id')
        sites=inp.sensors.copy()
        sites['estrato']=nats.estrato.loc[sites.id].to_numpy()
        sites['grupo']=a['groups']
        sites.to_csv(OUT/('piloto-nativo.csv' if native else 'piloto-100.csv'),index=False)
    return output

def scenarios(pop,native,orb):
    for p in ('S1','S2','S3'):
        yield p,20,'B',7,915,12,-132
    if orb!='crescimento' or pop not in (100,3000) or native:
        return
    for p,ppm in product(('S2','S3'),(0,50)):
        yield p,ppm,'B',7,915,12,-132
    for rec in ('A','C'):
        yield 'S2',20,rec,7,915,12,-132
    yield 'S2',20,'B',11,915,12,-132
    yield 'S2',20,'B',7,915,12,-134
    for p in ('S1','S2','S3'):
        yield p,20,'B',7,401.5,10,-132

def flag_rows(inp,schedule,event,sensors,seed,contested):
    rng=timed(seed)
    frame=schedule['table']
    begin=schedule['begin']
    channels=schedule['channels']
    air=toa(BY['AU915_SF12_BW125'],24)
    result=[]
    for i,gen in enumerate(event):
        possible=frame[(frame.t>=gen)&(frame.t<=gen+48*3600)]
        for node in sensors:
            ia,ib=inp.geometry_bounds[node:node+2]
            w=inp.w[ia:ib]
            candidates=[]
            for sat,local in possible.groupby('sat'):
                v=w[w[:,3]==sat]
                if not len(v):
                    continue
                tx=local.t.to_numpy()+60-np.ceil(contested/len(channels))*SENSOR_DUR
                ok,idx=within(v,tx,int(np.ceil(contested/len(channels))*SENSOR_DUR))
                if ok.any():
                    t=local.t.to_numpy()[ok]
                    candidate=np.arange(len(t)*3).reshape(-1,3)
                    pos=np.full(candidate.size,node+inp.ntowers,int)
                    heard,_=hearing(inp,sat,pos,(t[:,None]+4*sat+BEACON_STARTS).ravel())
                    passed=heard.reshape(-1,3).any(axis=1)
                    if passed.any():
                        candidates.append((t[passed][0],local.session.to_numpy()[ok][passed][0]))
            if candidates:
                base,sid=min(candidates)
                slot=rng.integers(0,contested)
                time=base+60-np.ceil(contested/len(channels))*SENSOR_DUR+(slot//len(channels))*SENSOR_DUR
                result.append((time+(SENSOR_DUR-air)/2,node,channels[slot%len(channels)],time,sid,i,gen))
    return pd.DataFrame(result,columns=['tx','node','channel','slot','session','evento','gerado_s'])

def alerts(inp,out,t,winner):
    demo,mode,policy=SYS['demonstrador']
    opp=opportunity(demo,mode,SITES['FAL'],policy)
    ts=opp[0][opp[4]]
    ts=ts[(ts>DAY)&(ts<END-3*DAY)]
    events=ts[np.linspace(0,len(ts)-1,6).astype(int)]+20
    p,q=np.radians(COORDS[:2])
    lat,lon=np.radians(inp.sensors[['lat','lon']].to_numpy()).T
    h=np.sin((lat-p)/2)**2+np.cos(lat)*np.cos(p)*np.sin((lon-q)/2)**2
    spatial=np.flatnonzero(2*6371*np.arcsin(np.sqrt(h))<=150)
    for slots in (3,6):
        schedule,assigned=setup(inp,winner,slots)
        for pol,rep in product(('S1','S2'),range(NREP)):
            seed=SEED+7919*rep
            bg,_,_=coordinated(inp,schedule,assigned,pol,seed,20,payload=11)
            flags=flag_rows(inp,schedule,events,spatial,seed+slots,slots)
            both=pd.concat((bg,flags),ignore_index=True)
            result=evaluate(inp,t,both,seed,payload=11,protection=winner)
            ok=result[0][-len(flags):] if len(flags) else np.array([],bool)
            got=flags.assign(ok=ok,delay_s=(result[2][-len(flags):]-flags.gerado_s) if len(flags) else [])
            for j,g in enumerate(events):
                f=got[got.evento==j]
                delay=f.delay_s[f.ok].to_numpy()/3600
                first=min(delay,default=np.inf)
                out['rajadas'].append(dict(orbita=inp.name,politica=pol,protecao=winner,replica=rep,vagas=slots,
                                     evento=j,inicio_s=g,na_regiao=len(spatial),tentativas=len(f),recebidas=len(delay),
                                     primeira_h=first,**{f'notificou_{h}h':int(first<=h) for h in (1,6,24)}))

def compare_scale(inp,out,a,b,t,protection):
    for strategy in ('fixa','convocada'):
        towers=tower_slots(inp,protection,strategy)
        out['janelas_escala'].extend(towers.attrs['minutos'].assign(n=inp.ntowers,
                                    estrategia=strategy).to_dict('records'))
        grants=towers.copy()
        grants['minuto']=(grants.tx//60).astype(int)
        if strategy=='convocada':
            gs=grants.groupby('minuto').size()

            maxbytes=int(gs.max())*3+17 if len(gs) else 17

            air=toa(BY['LoRa915_SF12_BW500'],maxbytes+13)
            assert air<1.25
            out['concessoes'].extend(grants.assign(n=inp.ntowers,estrategia=strategy,
                           beacon_aplicacao_B=grants.minuto.map(gs)*3+17)[['n','estrategia','local','tx',
                           'channel','minuto','beacon_aplicacao_B']].to_dict('records'))
        no_sensor=assess(inp,meta(inp,False,'R1',protection,0),towers,EMPTY,SEED,0,0,include_nodes=False)[3]
        for rep in range(NREP):
            seed=SEED+7919*rep
            sensor,det,stats=coordinated(inp,a,b,'S2',seed,20)
            li,_=det
            key=meta(inp,False,strategy,protection,rep,variante='escala')
            rec=assess(inp,key,towers,sensor,seed,len(b),stats['geradas'],li,stats,no_sensor,False)
            append_case(out,rec)
            yes=rec[4][2]
            sent=set(towers.orig)
            for name,r in inp.towers.groupby('local'):
                x=towers[towers.local==name]
                delay=x.tx-x.orig.map(inp.towers.tx)
                out['escala'].append(dict(key,torre=name,todos_quadros=len(r),com_vaga=len(x),
                                          sem_vaga=sum(i not in sent for i in r.orig),recebidos=int(yes[r.orig].sum()),
                                          p95_espera_s=q(delay,.95),max_espera_s=q(delay,1),
                                          fora_janela_original=int((x.tx.to_numpy()+AIR_TOWER>x.orig.map(inp.towers.los).to_numpy()).sum())))

def check_group_opportunities(inp,out,a):
    out['aproveitamento'].append(dict(orbita=inp.name,n=inp.ntowers,populacao=len(inp.sensors),nativa=False,
                                  politica='S2',protecao='PT',variante='visibilidade_grupos',freq_MHz=915,
                                  visibilidade_sat_min=a['visible'],sessao_sat_min=a['used'],
                                  ociosos_sat_min=a['visible']-a['used'],oportunidades_grupos=a['oportunidades_grupos'],
                                  contatos_com_chamada=a['contatos_com_chamada'],
                                  contatos_sem_chamada=a['oportunidades_grupos']-a['contatos_com_chamada']))

def persist(path,output):
    path.mkdir(exist_ok=True)
    for k,rows in output.items():
        if rows:
            pd.DataFrame(rows).to_csv(path/f'{k}.csv',index=False,float_format='%.7g')

def work(job):
    label='-'.join(map(str,job[:5]))
    path=OUT/'partes'/label
    output=rounds(job)
    persist(path,output)
    print(f'{label}: {len(output["cenarios"])} casos',flush=True)
    return label

def main():
    cli=argparse.ArgumentParser()
    cli.add_argument('etapa',choices=('protecao','matriz','escala','controle'))
    cli.add_argument('--protecao',default='PT',choices=POLICIES)
    cli.add_argument('--workers',type=int,default=4)
    x=cli.parse_args()
    root=OUT/'partes'
    root.mkdir(exist_ok=True)
    if x.etapa=='protecao':
        jobs=[('crescimento',100,10,False,'protecao',x.protecao)]
    elif x.etapa=='escala':
        jobs=[('crescimento',3000,n,False,'escala',x.protecao) for n in (41,57)]
    elif x.etapa=='controle':
        jobs=[('crescimento',n,10,False,'controle',x.protecao) for n in (100,3000)]
        jobs.extend(('crescimento',3000,n,False,'controle',x.protecao) for n in (41,57))
    else:
        jobs=[(o,n,10,False,'matriz',x.protecao) for o,n in product(('crescimento','demonstrador'),(100,200,1000,3000))]
        jobs.append(('crescimento',100,10,True,'matriz',x.protecao))
    with ProcessPoolExecutor(max_workers=min(x.workers,len(jobs))) as exe:
        list(exe.map(work,jobs))

if __name__=='__main__':
    main()
