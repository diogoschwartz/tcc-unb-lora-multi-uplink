"""Campanha LoRa com emissões, múltipla recepção e competição pareada."""
from collections import defaultdict
from dataclasses import dataclass,replace
from functools import cached_property
from itertools import product
from pathlib import Path
import argparse
import json
import time

import numpy as np
import pandas as pd
from numba import njit

from preparar import ROOT, DATA, R05, vectors
from rede05 import (BRAZIL,COORDS,SEED,END,DAY,C,selections,terminal_traffic,receive,TRAFFIC_COLUMNS,
                    SITES,state,opportunity)
from radio import BY,nominal,toa,gain,loss,rate_limit,probability

REPLICAS=3
CHANNELS=3
PATHS=8
MASK=10.
SENSOR_TX=19.1
AIR_TOWER=toa(BY['AU915_SF12_BW125'],63)
PREAMBLE=(8+4.25)*2**12/125000
RATES=(.01,.05,.20,1.)
SYS={name:(orbit,mode,policy) for name,orbit,mode,policy in selections() if name in ('demonstrador','crescimento')}
TOWERS10=('FAL','CHAPADA-1','pan-001','amf-BR-SM3','amf-BR-CST',
          'amf-BR-Sa3','amf-BR-Cui','pan-033','pan-002','pan-003')
TOWERS10=tuple([x for x in TOWERS10 if x in SITES and SITES[x]['country']=='Brazil']+
               [s['id'] for s in BRAZIL if s['id'] not in TOWERS10][:10-sum(x in SITES and SITES[x]['country']=='Brazil' for x in TOWERS10)])
MODE_KEYS={(915,12):'AU915_SF12_BW125',(915,10):'AU915_SF10_BW125',
           (401.5,12):'UHF401_SF12_BW125',(401.5,10):'UHF401_SF10_BW125'}

def timed(seed):
    return np.random.default_rng(seed)

@njit(cache=True)
def demodulate(start,finish,acquired,paths):
    ends=np.zeros(paths)
    ok=np.zeros(len(start),np.bool_)
    for j in range(len(start)):
        if acquired[j]:
            k=np.argmin(ends)
            if ends[k]<=start[j]:
                ends[k]=finish[j]
                ok[j]=True
    return ok

def integral(starts,ends,power,query):
    if len(starts)==0:
        return np.zeros_like(query)
    origin=starts.min()
    starts=starts-origin
    ends=ends-origin
    query=query-origin
    i=np.argsort(starts,kind='stable')
    j=np.argsort(ends,kind='stable')
    a,b=starts[i],ends[j]
    ia,ib=np.searchsorted(a,query,side='left'),np.searchsorted(b,query,side='left')
    pa,pb=power[i],power[j]
    return query*(np.r_[0,np.cumsum(pa)][ia]-np.r_[0,np.cumsum(pb)][ib])-(
                  np.r_[0,np.cumsum(pa*a)][ia]-np.r_[0,np.cumsum(pb*b)][ib])

def reception(rx,channel,params):
    tx,finish,p_dbm,pre,sf,gate,coin=rx
    p=10**((p_dbm+135)/10)
    good_pre=np.ones(len(tx),bool)
    good_frame=np.ones(len(tx),bool)
    for c in range(params.channels):
        ids=np.flatnonzero(channel==c)
        for ff in np.unique(sf[ids]):
            targets=ids[sf[ids]==ff]
            sources=ids if params.cross else targets
            s,e=tx[targets],finish[targets]
            prep=np.minimum(s+pre[targets],e)
            if params.capture:
                i0=integral(tx[sources],finish[sources],p[sources],s)
                all_pre=integral(tx[sources],finish[sources],p[sources],prep)-i0
                all_frame=integral(tx[sources],finish[sources],p[sources],e)-i0

                good_pre[targets]=all_pre<=p[targets]*(prep-s)*1.25118864+1e-5
                good_frame[targets]=all_frame<=p[targets]*(e-s)*1.25118864+1e-5
            else:
                ids2=sources[np.argsort(tx[sources])]
                a=tx[ids2]
                b=np.sort(finish[ids2])
                overlaps=np.searchsorted(a,e,side='left')-np.searchsorted(b,s,side='right')>1
                preloss=np.searchsorted(a,prep,side='left')-np.searchsorted(b,s,side='right')>1
                good_pre[targets]=~preloss
                good_frame[targets]=~overlaps
    this_order=np.argsort(tx,kind='stable')
    have_path=np.empty(len(tx),bool)
    have_path[this_order]=demodulate(tx[this_order],finish[this_order],
                                    ((gate>=3)&good_pre)[this_order],PATHS)
    return np.select([gate==0,gate==1,gate==2,~good_pre,~have_path,~good_frame,~coin],
                     [0,1,2,3,4,5,6],default=7)

@dataclass(frozen=True)
class Setting:
    freq:float
    sf:int
    channels:int=CHANNELS
    capture:bool=True
    cross:bool=True
    extra_loss:float=0
    snr:float=-22.8
    hil:str='condicional'

class OrbitInput:
    def __init__(self,name,n,realization,ntowers):
        self.name=name
        self.orbit,self.base_mode,self.base_policy=SYS[name]
        self.ntowers=ntowers
        ids = list(TOWERS10) if ntowers==10 else [v['id'] for v in BRAZIL]
        sensors=pd.read_csv(DATA/('sensores.csv' if realization==1 else 'sensores-realizacao2.csv')).iloc[:n]
        locations=pd.read_csv(DATA/'torres-41.csv').set_index('id').loc[ids].reset_index()
        self.sensors=sensors
        self.sites=locations
        all_nodes=pd.concat([locations,sensors],ignore_index=True)
        self.xyz,self.up=vectors(all_nodes.lat.to_numpy(),all_nodes.lon.to_numpy(),all_nodes.alt_m.to_numpy())
        suffix='' if realization==1 else '-r2'
        windows=np.load(DATA/f'janelas-{name}{suffix}.npz')['windows']
        self.w=windows[:np.searchsorted(windows[:,0],n)]
        self.geometry_bounds=np.searchsorted(self.w[:,0],np.arange(n+1))
        self.pos,self.vel=map(np.asarray,zip(*(state(10,key) for key in self.orbit.sats)))

    @cached_property
    def towers(self):
        values=[]
        for i,entry in enumerate(BRAZIL):
            if entry['id'] in self.sites.id.values:
                values.extend(terminal_traffic(self.orbit,self.base_mode,entry,timed(SEED+i),'T1 D2',self.base_policy))
        df=pd.DataFrame(values,columns=TRAFFIC_COLUMNS).sort_values('tx').reset_index(drop=True)
        df['node']=self.sites.id.reset_index().set_index('id')['index'].loc[df.local].to_numpy()

        df['air']=AIR_TOWER
        return df

    @cached_property
    def pass_index(self):
        w=self.w
        key=w[:,3]*10000+w[:,4]
        codes,idx,counts=np.unique(key,return_inverse=True,return_counts=True)
        start=np.full(len(codes),int(END),int)
        stop=np.zeros(len(codes),int)
        np.minimum.at(start,idx,w[:,1])
        np.maximum.at(stop,idx,w[:,2])
        counts=np.bincount(idx, minlength=len(codes))
        visited=np.unique(np.stack((idx,w[:,0]),axis=1),axis=0)
        visible_unique=np.bincount(visited[:,0],minlength=len(codes))
        return codes,start,stop,visible_unique

    def columns(self,setting,tx,node,sat,tower):
        def geo(t, want_e=True):
            z=np.clip(t/10,0,self.pos.shape[-1]-1.0000001)
            k=z.astype(np.int32)
            f=z-k
            p=self.pos[sat,:,k]*(1-f[:,None])+self.pos[sat,:,k+1]*f[:,None]
            v=self.vel[sat,:,k]*(1-f[:,None])+self.vel[sat,:,k+1]*f[:,None]
            delta=p-self.xyz[node]
            d=np.linalg.norm(delta,axis=1)
            vr=np.einsum('ij,ij->i',delta,v)/d
            if want_e:
                el=np.degrees(np.arcsin(np.clip(np.einsum('ij,ij->i',self.up[node],delta)/d,-1,1)))
                return d,vr,el
            return vr
        code=np.where(tower,12,setting.sf)
        air=np.where(tower,AIR_TOWER,toa(BY[MODE_KEYS[(setting.freq,setting.sf)]],24))
        mid=tx+.5*air
        d,v,e=geo(mid)
        visible=e>=MASK
        d,v,e=d[visible],v[visible],e[visible]
        mid=mid[visible]

        def radial(local):
            z=np.clip(local/10,0,self.pos.shape[-1]-1.0000001)
            k=z.astype(np.int32)
            f=z-k
            delta=self.pos[sat,:,k]*(1-f[:,None])+self.pos[sat,:,k+1]*f[:,None]-self.xyz[node[visible]]
            vv=self.vel[sat,:,k]*(1-f[:,None])+self.vel[sat,:,k+1]*f[:,None]
            return np.einsum('ij,ij->i',delta,vv)/np.linalg.norm(delta,axis=1)
        a=np.abs(radial(mid+10)-radial(mid-10))/20 if len(mid) else mid
        rate=a*setting.freq*1e6/C
        offset=np.abs(v)*setting.freq*1e6/C
        is_tower=tower[visible]
        code=code[visible]
        rx=np.where(is_tower,22,SENSOR_TX-setting.extra_loss)+8+gain(e,'patch','pior')-3-loss(d,setting.freq)
        g=np.zeros(len(mid),np.int8)
        p=np.zeros(len(mid))
        for s in np.unique(code):
            ix=code==s
            mode=BY[MODE_KEYS[(setting.freq,int(s))]]
            pol=replace(nominal(mode),snr=setting.snr,mapping=setting.hil)
            mar=rx[ix]-mode.sens
            power=mar>=3
            cfo=offset[ix]<=31250
            drift=rate[ix]<(300 if s==12 else rate_limit(mode,pol))
            g[ix]=np.select([~power,~cfo,~drift],[0,1,2],3)
            p[ix]=probability(mode,pol,mar,rate[ix])
        arrival=tx[visible]+d/C
        return visible,(arrival,arrival+air[visible],rx,(8+4.25)*np.exp2(code)/125000,code,g),p,e,rate,offset

def requested_traffic(inp,p,seed,toa_sensor,policy='uniforme'):
    eligible=np.flatnonzero(inp.w[:,2]-inp.w[:,1]>=toa_sensor)
    rng=timed(seed)
    chosen=eligible[rng.random(len(eligible))<p]
    rows=inp.w[chosen]
    start=rows[:,1].astype(float)
    if policy=='uniforme':
        start+=rng.random(len(rows))*(rows[:,2]-rows[:,1]-toa_sensor)
    return start,rows[:,0],rows[:,3],rows[:,4],np.full(len(rows),np.nan),len(eligible),len(rows)

def summary_traffic(inp,seed,toa_sensor):
    rng=timed(seed)
    starts=[]
    node=[]
    sat=[]
    passage=[]
    generated=[]
    phases=rng.uniform(0,DAY,len(inp.sensors))
    for j,(a,b) in enumerate(zip(inp.geometry_bounds,inp.geometry_bounds[1:])):
        w=inp.w[a:b]
        window=w[:,2]-w[:,1]>=toa_sensor
        w=w[window]
        if not len(w):
            continue
        local=np.arange(phases[j],END,DAY)
        ix=np.searchsorted(w[:,1],local,side='right')
        before=np.maximum(0,ix-1)
        can=(np.minimum(w[before,2],local+DAY)-np.maximum(w[before,1],local)>=toa_sensor)
        ix=np.where(can,before,ix)
        ok=ix<len(w)
        ix=ix[ok]
        local=local[ok]
        left=np.maximum(w[ix,1],local)
        right=np.minimum(w[ix,2],local+DAY)-toa_sensor
        ok=right>=left
        ix=ix[ok]
        starts.extend(left[ok]+rng.random(ok.sum())*(right[ok]-left[ok]))
        generated.extend(local[ok])
        node.extend([j]*len(ix))
        sat.extend(w[ix,3])
        passage.extend(w[ix,4])
    return tuple(map(np.asarray,(starts,node,sat,passage,generated)))+(len(inp.w),len(starts),len(inp.sensors)*int(END/DAY))

LOSS_NAMES=('margem','offset','taxa','preambulo','demodulacao','sobreposicao','prob_HIL','recebido')
SHA=ROOT/'config.json'

def emissions(inp,sensors,seed):
    start,node,sat,passage,generated,*_=sensors
    t=inp.towers
    nt=len(t)
    return (np.concatenate((t.tx.to_numpy(),start)),
            np.concatenate((t.node.to_numpy(),node.astype(int)+inp.ntowers)),
            np.r_[np.ones(nt,bool),np.zeros(len(start),bool)],
            np.r_[timed(SEED+17).integers(0,24,nt),timed(seed+17).integers(0,24,len(start))])

def choose_ch(rn,tower,reserved,count):
    if not reserved:
        return rn%count
    return np.where(tower,0,1+rn%(count-1))

def records(inp,setting,tx,node,tower,seed,rcv=None):
    for s in range(len(inp.orbit.sats)):

        visible,r,p,e,rate,offset=inp.columns(setting,tx,node,s,tower)
        j=np.flatnonzero(visible)
        nt=len(inp.towers)
        r01=np.empty(len(j))
        m=j<nt
        r01[m]=timed(SEED+31+s).random(nt)[j[m]]
        draw=timed(seed+31+s).random(len(tx)-nt)
        r01[~m]=draw[j[~m]-nt]
        yield s,j,(*r,r01<p),e,rate,offset

def extract_passages(inp,tx,rx_map,sensors,results,reserved,setting,params):
    codes,a,b,visible=inp.pass_index
    nt=len(inp.towers)
    t=inp.towers
    cids=np.searchsorted(codes,sensors[2]*10000+sensors[3])
    n=len(codes)
    rows=[]
    requested_unique=np.unique(np.column_stack((cids,sensors[1])),axis=0)
    u=np.bincount(requested_unique[:,0].astype(int),minlength=n)
    target=np.bincount(cids,minlength=n)
    target_rx=np.bincount(cids,weights=results[nt:],minlength=n)
    for s,(idx,r,_,loss_state,channel) in rx_map.items():
        js=np.flatnonzero(codes//10000==s)
        pass_idx=np.searchsorted(a[js],r[0],side='right')-1
        valid=(pass_idx>=0)&(r[0]<b[js[np.maximum(pass_idx,0)]])
        order=np.flatnonzero(valid)
        order=order[np.argsort(pass_idx[order],kind='stable')]
        offsets=np.searchsorted(pass_idx[order],np.arange(len(js)+1))
        for k,codeid in enumerate(js):
            ix=order[offsets[k]:offsets[k+1]]
            node=idx[ix]
            rec=loss_state[ix]
            sel=channel[ix]
            is_s=node>=nt
            count=np.bincount(sel,weights=(r[1][ix]-r[0][ix]),minlength=setting.channels)
            rows.append(dict(params,sat=s,passagem=int(codes[codeid]%10000),aos_s=a[codeid],los_s=b[codeid],
                sensores_visiveis=int(visible[codeid]),sensores_aptos_na_janela=int(visible[codeid]),
                sensores_transmitiram_alvo=int(u[codeid]),tentativas_alvo=int(target[codeid]),
                sensores_ouvidos=int(len(np.unique(sensors[1][node[is_s]-nt]))),
                tentativas_sensores_no_receptor=int(is_s.sum()),mensagens_sensor_recebidas_receptor=int((rec[is_s]==7).sum()),
                mensagens_recebidas_missao_alvo=int(target_rx[codeid]),torres_ouvidas=int(len(np.unique(t.node.to_numpy()[node[~is_s]]))),
                tentativas_torres=int((~is_s).sum()),ocupacao_oferecida_s_por_canal='|'.join(f'{x:.3f}' for x in count)))
    return rows

def regional(inside,event_times,inp,q,policy,activity,seed,air):
    rows=[]
    events=[]
    for label,start in enumerate(event_times):
        event_seed=seed+65537*label
        picked=inside[timed(event_seed).random(len(inside))<activity]
        sent=defer=deferred_flags=expired=censored=0
        for n in picked:
            decision=timed(event_seed+3701+int(n)*31)
            l,r=inp.geometry_bounds[n:n+2]
            choices=inp.w[l:r]
            choices=choices[(choices[:,2]>=start+air)&(choices[:,1]<=min(start+48*3600,END)-air)]
            allowed=choices[(np.minimum(choices[:,2],start+48*3600)-np.maximum(choices[:,1],start))>=air]
            real=allowed[decision.random(len(allowed))<q]
            if len(real):
                node,a,b,sat,passage=real[0]
                earlier=np.flatnonzero((allowed[:,1]==a)&(allowed[:,3]==sat))[0]
                defer+=earlier
                deferred_flags+=int(earlier>0)
                left=max(start,a)
                right=min(b,start+48*3600)-air
                at=left if policy=='abertura' else left+decision.random()*(right-left)
                rows.append((at,node,sat,passage,start,label))
                sent+=1
            else:
                defer+=len(allowed)
                deferred_flags+=int(len(allowed)>0)
                if start+48*3600>=END:
                    censored+=1
                else:
                    expired+=1
        events.append(dict(evento=label,inicio_s=start,duracao_s=600,na_regiao=len(inside),
                           geradas=len(picked),emitidas=sent,deferimentos=defer,flags_deferidas=deferred_flags,
                           expiradas_sem_tentativa=expired,censuradas=censored))
    matrix=np.array(rows,dtype=float).reshape(-1,6)
    return tuple(matrix[:,i].astype(int if i in (1,2,3,5) else float) for i in range(5))+(sum(e['geradas'] for e in events),len(rows)),events,matrix[:,5].astype(int)

def receive_set(inp,setting,sensors,seed,params,include_pass=True,details=True):
    tx,node,tower,rn=emissions(inp,sensors,seed)
    nt=len(inp.towers)
    packets=inp.towers
    l=packets.geracao.to_numpy()
    r=packets.los.to_numpy()
    target=packets.sat.to_numpy()
    health=(packets.tipo.to_numpy()==0)
    receivers=list(records(inp,setting,tx,node,tower,seed))
    for reserved in (False,True):
        setting_name='reservado' if reserved else 'compartilhado'
        info=dict(params,canal=setting_name)
        decoded=np.zeros(len(tx),np.uint8)
        first=np.full(len(tx),np.inf)
        channel=choose_ch(rn,tower,reserved,setting.channels)
        match={}
        health_rx=[]
        reasons=np.zeros((2,len(LOSS_NAMES)),dtype=np.int64)
        for s,j,rx,e,rate,offset in receivers:
            codes=reception(rx,channel[j],setting)
            match[s]=(j,rx,e,codes,channel[j])
            ok=codes==7
            decoded[j[ok]]+=1
            first[j[ok]]=np.minimum(first[j[ok]],rx[1][ok])
            for pos,flt in enumerate((j<nt,j>=nt)):
                reasons[pos]+=np.bincount(codes[flt],minlength=len(LOSS_NAMES))
            sensor_i=np.flatnonzero(j>=nt)
            soi=sensor_i[np.argsort(rx[0][sensor_i])]
            st=rx[0][soi]
            chosen=np.flatnonzero(j<nt)
            for k in chosen:
                i=j[k]
                if target[i]!=s or not health[i]:
                    continue
                left,right=np.searchsorted(st,[l[i]-3,r[i]])
                ss=soi[left:right]
                ss=ss[rx[1][ss]>l[i]]
                load=np.unique(node[j[ss]])
                result_sensors=np.unique(j[ss[codes[ss]==7]])
                occupied=np.bincount(channel[j[ss]],weights=np.minimum(r[i],rx[1][ss])-np.maximum(l[i],rx[0][ss]),
                                     minlength=setting.channels)
                if details:
                    health_rx.append(dict(info,emissao=int(i),local=packets.local.iloc[i],sat=s,tx_s=tx[i],
                        janela_ini_s=l[i],janela_fim_s=r[i],elevacao_deg=e[k],rate_hz_s=rate[k],rx_dBm=rx[2][k],
                        sensores_unicos_na_janela=len(load),tentativas_sensor_na_janela=len(ss),
                        mensagens_sensor_recebidas_na_janela=len(result_sensors),sat_ok=int(ok[k]),motivo_receptor=LOSS_NAMES[codes[k]],
                        airtime_oferecido_sensor_s=float(occupied.sum()),
                        airtime_sensor_s_por_canal='|'.join(f'{x:.4f}' for x in occupied)))
        for row in health_rx:
            row['missao_ok']=int(decoded[row['emissao']]>0)
        ok_s=decoded[nt:]>0
        ok_t=decoded[:nt]>0
        first=first[nt:]
        delay=first-sensors[4]
        observed=delay[np.isfinite(delay)]
        position=packets.local.to_numpy()
        fal=(position=='FAL')&health
        aggregate=dict(info,tentativas_sensores=len(ok_s),oportunidades_ou_flags=sensors[5],
                       p_realizado=len(ok_s)/max(1,sensors[5]),transmissores_unicos=len(np.unique(sensors[1])),
                       mensagens_unicas_a_bordo=int(ok_s.sum()),bytes_aplicacao_a_bordo=int(ok_s.sum())*11,
                       sensores_distintos_entregaram=len(np.unique(sensors[1][ok_s])),
                       recepcoes_sensores_total=int(decoded[nt:].sum()),duplicatas_a_bordo=int((decoded[nt:]-ok_s).sum()),
                       geradas=sensors[7] if len(sensors)>7 else np.nan,
                       atraso_p50_h=np.quantile(observed,.5)/3600 if len(observed) else np.nan,
                       atraso_p95_h=np.quantile(observed,.95)/3600 if len(observed) else np.nan,
                       health_FAL_total=int(fal.sum()),health_FAL_ok=int((fal&ok_t).sum()),
                       health_total=int(health.sum()),health_ok=int((health&ok_t).sum()),
                       **{f'receptor_torres_{n}':int(v) for n,v in zip(LOSS_NAMES,reasons[0])},
                       **{f'receptor_sensores_{n}':int(v) for n,v in zip(LOSS_NAMES,reasons[1])})
        assert reasons.sum()==sum(len(v[0]) for v in match.values())
        assert decoded[nt:].sum()==ok_s.sum()+aggregate['duplicatas_a_bordo']
        passes=extract_passages(inp,tx,match,sensors,decoded>0,reserved,setting,info) if include_pass else []
        yield aggregate,health_rx,passes,delay

def params(inp,n,setting,rep,test,**extra):
    return dict(orbita=inp.name,arquitetura=inp.orbit.name,satelites=len(inp.orbit.sats),frequencia_MHz=setting.freq,
                SF_sensor=setting.sf,SF_torre=12,populacao=n,torres=inp.ntowers,replica=rep,tipo=test,
                canais=setting.channels,captura=setting.capture,inter_sf=setting.cross,perda_extra_sensor_dB=setting.extra_loss,snr_base=setting.snr,composicao_HIL=setting.hil,
                **extra)

def validation():
    from importlib.util import spec_from_file_location,module_from_spec
    p=ROOT.parent/'triagem.py'
    spec=spec_from_file_location('triagem_anterior',p)
    tri=module_from_spec(spec)
    spec.loader.exec_module(tri)
    seed=timed(SEED)
    original=pd.read_csv(ROOT.parent/'concorrencia-sf12.csv')
    for i,n in enumerate(original.sensores_tentando_por_janela):
        rr=np.array([tri.trial(seed,n,tri.toa(tri.BY['AU915_SF12_BW125'],25),AIR_TOWER) for _ in range(100)])
        assert abs(rr[:,1].mean()*10-original.torres_sem_colisao_pct.iloc[i])<1e-6
    ala=[]
    for sf in (10,12):
        air=toa(BY[MODE_KEYS[(915,sf)]],24)
        n=int(round(-np.log(.9)*8*300/2/air))
        vals=[]
        for j in range(100):
            t=seed.uniform(0,300-air,n)
            mode=np.repeat(sf,n)
            rx=(t,t+air,np.full(n,-125.),np.full(n,air*.3),mode,np.full(n,3),np.ones(n,bool))
            vals.append(np.mean(reception(rx,seed.integers(0,8,n),Setting(915,sf,8,False,False))==7))
        ala.append(dict(SF=sf,airtime_s=air,tentativas=n,aproximacao=np.exp(-2*n*air/2400),
                        media_sem_colisao=np.mean(vals),repeticoes=100))
    pd.DataFrame(ala).to_csv(ROOT/'validacao-aloha.csv',index=False)
    for sf,value in ((12,1.483),(11,.823),(10,.371),(9,.206)):
        assert abs(toa(BY[f'AU915_SF{sf}_BW125'],24)-value)<.003
    h,R,e=550,6371.,np.radians(20)
    theta=np.arccos(R/(R+h)*np.cos(e))-e
    print(f'Footprint de referência raio {R*theta:.1f} km; área {2*np.pi*R**2*(1-np.cos(theta)):.0f} km²; passagem zenital {2*theta/np.sqrt(398600.8/(R+h)**3)/60:.2f} min (Terra sem rotação)',flush=True)
    print(f'Doppler 401,5/868,1: {401.5/868.1:.4f}',flush=True)
    rr=[]
    for name in SYS:
        inp=OrbitInput(name,200,1,41)
        traffic=inp.towers
        rec=receive(traffic[list(TRAFFIC_COLUMNS)],inp.base_mode)
        reference=pd.read_csv(R05/'rodada05-tráfego.csv').query("opcao==@name and terminais==41 and trafego=='T1 D2'").iloc[0]
        assert len(traffic)==reference.tentados and len(rec)==reference.recebidos
        assert rec.bytes.sum()==reference.bytes_recebidos
        time_s,node,sat,ps,gen=tuple(np.array([],dtype=int) for _ in range(5))
        setting=Setting(915,12)
        for baseline,*_ in receive_set(inp,setting,(time_s,node,sat,ps,gen,0,0),SEED,params(inp,200,setting,0,'referencia'),
                                     include_pass=False,details=False):
            rr.append(dict(orbita=name,tentativas_R05=len(traffic),recebidos_R05=len(rec),bytes_R05=rec.bytes.sum(),
                           canal=baseline['canal'],torres_health_total=baseline['health_total'],health_novo=baseline['health_ok'],
                           denominador_R05='T0 + lotes D2; método original, alvo único',denominador_novo='T0 health check; vários receptores'))
    pd.DataFrame(rr).to_csv(ROOT/'validacao-linha-base.csv',index=False)
    capture=[]
    for e1,e2,label in ((21,86,'sensor forte'),(86,21,'torre forte')):
        mode=BY['AU915_SF12_BW125']
        el=np.array([e1,e2])
        from radio import slant
        pr=np.array([22,SENSOR_TX])+8+gain(el,'patch','pior')-3-loss(slant(550,el),915)
        for delta in (0,.5,1.25):

            st=np.array([0.,delta])
            en=st+[AIR_TOWER,toa(mode,24)]
            rx=(st,en,pr,np.full(2,PREAMBLE),np.full(2,12),np.full(2,3),np.ones(2,bool))
            for use in (True,False):
                result=reception(rx,np.zeros(2,int),Setting(915,12,capture=use))
                capture.append(dict(caso=label,elevacao_torre=e1,elevacao_sensor=e2,torre_rx_dBm=pr[0],
                 sensor_rx_dBm=pr[1],delta_rx_sensor_menos_torre_dB=pr[1]-pr[0],sensor_inicio_rel_s=delta,
                 fase_torre='preambulo' if delta<PREAMBLE else 'quadro',captura=use,
                 torre_resultado=LOSS_NAMES[result[0]],sensor_resultado=LOSS_NAMES[result[1]]))
    pd.DataFrame(capture).to_csv(ROOT/'captura-dirigida.csv',index=False)
    print('Reprodução de triagem, ALOHA e linha de base R05 conferida.',flush=True)

def stream_outputs(prefix,scenarios):
    for table in ('cenarios','torres','passagens','eventos'):
        path=ROOT/f'{prefix}-{table}.csv'
        if path.exists():
            path.unlink()
    def append(table,rows):
        if rows:
            path=ROOT/f'{prefix}-{table}.csv'
            pd.DataFrame(rows).to_csv(path,index=False,mode='a',header=not path.exists(),float_format='%.7g')
    for i,(inp,setting,sensors,info,events,ids,passes) in enumerate(scenarios,1):
        seed=SEED+7919*info['replica']
        for s,t,w,delay in receive_set(inp,setting,sensors,seed,info,include_pass=passes):
            if events:
                count=[]
                for e in events:
                    dd=delay[ids==e['evento']]
                    finite=dd[np.isfinite(dd)]
                    first=finite.min()/3600 if len(finite) else np.inf
                    count.append(dict(info,canal=s['canal'],**e,lat_FAL_regional_primeira_flag_h=first,
                        unicas_a_bordo=int(len(finite)),inicio_utc=(pd.Timestamp('2027-01-01',tz='UTC')+pd.Timedelta(seconds=e['inicio_s'])).isoformat(),
                        **{f'primeira_ate_{h}h':int(first<=h) for h in (6,24,48)},
                        **{f'flags_ate_{h}h':int((finite<=h*3600).sum()) for h in (6,24,48)}))
                append('eventos',count)
            append('cenarios',[s])
            append('torres',t)
            append('passagens',w)
        if i%5==0:
            print(prefix,i,info,flush=True)

def controlled(name,spec='principal'):
    nsp=(3000,) if spec=='principal' else (200,20000) if spec=='stress' else (3000,)
    for n in nsp:
        inp=OrbitInput(name,n,1,10)
        if spec=='principal':
            settings=[Setting(f,sf) for f,sf in product((915,401.5),(12,10))]
            rates=(0,)+RATES
            reps=3
        elif spec=='stress':
            settings=[Setting(915,12)]
            rates=(0,.05,1.)
            reps=1
        else:
            settings=[Setting(915,12,capture=False),Setting(915,10,cross=False),Setting(915,12,channels=8),
                      Setting(915,12,extra_loss=6),Setting(915,12,snr=-20),Setting(915,12,hil='produto')]
            rates=(0,.05)
            reps=2
        for setting in settings:
            duration=toa(BY[MODE_KEYS[(setting.freq,setting.sf)]],24)
            for p,rep in product(rates,range(reps)):
                traffic=requested_traffic(inp,p,SEED+7919*rep,duration)
                info=params(inp,n,setting,rep,'carga',p_solicitado=p)
                yield inp,setting,traffic,info,[],None,rep==0

def periodic(name):
    for spatial,ntowers in ((1,10),(2,10),(1,41)):
        inp=OrbitInput(name,3000,spatial,ntowers)
        for f,sf,rep in product((915,401.5),(10,12),range(2 if spatial==1 and ntowers==10 else 1)):
            setting=Setting(f,sf)
            a=toa(BY[MODE_KEYS[(f,sf)]],24)
            tr=summary_traffic(inp,SEED+7919*rep,a)
            yield inp,setting,tr,params(inp,3000,setting,rep,'resumo_diario',realizacao_espacial=spatial),[],None,rep==0

def event_cases(name):
    inp=OrbitInput(name,3000,1,10)
    wsp=SYS['demonstrador']
    opp=opportunity(wsp[0],wsp[1],SITES['FAL'],wsp[2])
    t=opp[0][opp[4]]
    t=t[(t>DAY)&(t<END-3*DAY)]
    times=t[np.linspace(0,len(t)-1,6).astype(int)]
    for f,sf,radius,activity in product((915,401.5),(10,12),(50,150),(.5,1.)):
        setting=Setting(f,sf)
        a=toa(BY[MODE_KEYS[(f,sf)]],24)
        ps=inp.sensors
        lat1,lon1=map(np.radians,COORDS[:2])
        lat2,lon2=np.radians(ps.lat),np.radians(ps.lon)
        s=np.sin((lat2-lat1)/2)**2+np.cos(lat1)*np.cos(lat2)*np.sin((lon2-lon1)/2)**2
        inside=np.flatnonzero(2*6371*np.arcsin(np.sqrt(s))<=radius)
        for timing,rep in product(('antes','durante'),range(2)):
            ts=times+(-120 if timing=='antes' else 20)
            for pol,q in [('abertura',1.),('uniforme',1.),*[( 'admissao',p) for p in (.10,.25,.50,1.)]]:
                tr,events,ids=regional(inside,ts,inp,q,pol,activity,SEED+7919*rep,a)
                info=params(inp,3000,setting,rep,'flag',raio_km=radius,atividade=activity,politica=pol,q=q,momento=timing,
                            evento_lat=COORDS[0],evento_lon=COORDS[1])
                yield inp,setting,tr,info,events,ids,False

def main():
    p=argparse.ArgumentParser()
    p.add_argument('target',choices=('validacao','principal','stress','sensibilidade','periodico','rajada'))
    p.add_argument('orbit',choices=tuple(SYS),nargs='?')
    args=p.parse_args()
    if args.target=='validacao':
        validation()
        return
    if args.target=='periodico':
        configs=periodic(args.orbit)
    elif args.target=='rajada':
        configs=event_cases(args.orbit)
    else:
        configs=controlled(args.orbit,args.target)
    stream_outputs(f'{args.target}-{args.orbit}',configs)

if __name__=='__main__':
    main()
