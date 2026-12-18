"""Geometria, agenda, relógio e avaliação de recepção para a coordenação v2."""
from dataclasses import replace
from functools import cached_property
from pathlib import Path
from collections import defaultdict
import sys

import numpy as np
import pandas as pd
from numba import njit

OUT=Path(__file__).resolve().parent
STUDY=OUT.parent/'cerrado'
sys.path.insert(0,str(STUDY))
from simulacao import (OrbitInput, Setting, SEED, END, DAY, AIR_TOWER, BY, toa, TOWERS10, C, state, timed,
    reception, gain, loss, LOSS_NAMES, terminal_traffic, TRAFFIC_COLUMNS)
from preparar import DATA, TO, vectors
from rede05 import CATALOG, site_coords

CYCLE=60
BEACON_END=12
TOWER_END=24
NMIN=int(END//CYCLE)
SENSOR_DUR=2.
TOWER_DUR=3.
BEACON_STARTS=np.array([0,1.25,2.50])
BEACON_AIR=toa(BY['LoRa915_SF12_BW500'],30)
GUARD=.020
BOOT=timed(SEED+82).multinomial(30,[1/30]*30,size=500)
TOWER_FIELDS=['tx','channel','orig']

class Inputs(OrbitInput):
    def __init__(self,design,n,nt=10,native=False):
        super().__init__(design,n,1,10 if nt==57 else nt)
        if native:
            index=pd.read_csv(DATA/'sensores-com-estratos.csv')
            native_classes=['savana','savana aberta','florestal','aberta natural']
            eligible=index[(index.realizacao==1)&index.estrato.isin(native_classes)].id.to_numpy()
            chosen=timed(SEED+81).choice(eligible,n,replace=False)
            indices=np.sort(chosen)
            self.sensors=pd.read_csv(DATA/'sensores.csv').iloc[indices].reset_index(drop=True)
            archive=np.load(DATA/f'janelas-{design}.npz')['windows']
            remap=np.full(20000,-1)
            remap[indices]=np.arange(n)
            vals=remap[archive[:,0]]
            self.w=archive[vals>=0].copy()
            self.w[:,0]=vals[vals>=0]
            self.geometry_bounds=np.searchsorted(self.w[:,0],np.arange(n+1))
        if nt==57:
            self.ntowers=nt
            self.sites=pd.DataFrame([(x['id'],*site_coords(x)) for x in CATALOG['sites']],
                                   columns=['id','lat','lon','alt_m'])
        points=pd.concat([self.sites,self.sensors],ignore_index=True)
        self.xyz,self.up=vectors(points.lat.to_numpy(),points.lon.to_numpy(),points.alt_m.to_numpy())

    @cached_property
    def towers(self):
        vals=[]
        ids=set(self.sites.id)
        ordered=[x for x in CATALOG['sites'] if x['country']=='Brazil']
        ordered.extend(x for x in CATALOG['sites'] if x['country']!='Brazil')
        for i,site in enumerate(ordered):
            if site['id'] in ids:
                vals.extend(terminal_traffic(self.orbit,self.base_mode,site,timed(SEED+i),'T1 D2',self.base_policy))
        df=pd.DataFrame(vals,columns=TRAFFIC_COLUMNS).sort_values('tx').reset_index(drop=True)
        df['node']=self.sites.id.reset_index().set_index('id')['index'].loc[df.local].to_numpy()
        df['orig']=np.arange(len(df))
        df['channel']=timed(SEED+17).integers(0,24,len(df))%3
        return df

def phases(protection):

    return (TOWER_END if protection!='PF' else BEACON_END,
            (0,1,2) if protection=='PT' else (1,2))

def group_nodes(inp,capacity):
    """Recursive spatial bisection, with leaves of nearly equal size."""
    x,y=TO.transform(inp.sensors.lon.to_numpy(),inp.sensors.lat.to_numpy())
    xy=np.column_stack((x,y))
    ng=int(np.ceil(len(xy)/capacity))
    def split(indices,n):
        if n==1:
            return [indices]
        a=n//2
        direction=np.ptp(xy[indices],axis=0).argmax()
        ids=indices[np.argsort(xy[indices,direction],kind='stable')]
        boundary=int(round(len(ids)*a/n))
        return split(ids[:boundary],a)+split(ids[boundary:],n-a)
    members=split(np.arange(len(xy)),ng)
    g=np.empty(len(xy),int)
    rank=np.empty(len(xy),int)
    for i,v in enumerate(members):
        g[v]=i
        rank[v]=np.arange(len(v))
    assert max(map(len,members))<=capacity
    return g,rank

@njit(cache=True)
def geometrical_counts(w,groups,ns,ng,node_start):
    result=np.zeros((ns,NMIN,ng),np.int16)
    seen=np.zeros((ns,NMIN),np.bool_)
    for node,a,b,s,p in w:
        for j in range(max(0,a//60),min(NMIN,(b+59)//60)):
            seen[s,j]=True
        for j in range(max(0,(a+59)//60),min(NMIN,(b-node_start-2)//60+1)):
            result[s,j,groups[node]]+=1
    return result,seen

@njit(cache=True)
def predictable_beacons(w,groups,pos,xyz,up,pattern,begin,ng):
    ns=len(pos)
    quality=np.zeros((ns,NMIN,ng),np.int16)
    for node,a,b,s,p in w:
        for j in range(max(0,(a+59)//60),min(NMIN,(b-begin-2)//60+1)):
            delta=pos[s,j]-xyz[node]
            d=np.sqrt(np.dot(delta,delta))
            angle=np.degrees(np.arcsin(min(1.,max(-1.,np.dot(delta,up[node])/d))))
            idx=min(360,max(0,int(angle*4)))
            fspl=20*np.log10(4*np.pi*d*923.3e6/C)
            rx=29.2-3+pattern[idx]-fspl
            if angle>=10 and rx>=-129:
                quality[s,j,groups[node]]+=1
    return quality

@njit(cache=True)
def allocate(counts,quality):
    ns,nm,ng=counts.shape
    result=np.full((ns,nm),-1,np.int32)
    last=np.full(ng,-999,dtype=np.int32)

    for j in range(nm):
        for s in range(ns):
            chosen=-1
            best=-1.
            for g in range(ng):
                wait=j-last[g]
                if counts[s,j,g]==0 or wait<15:
                    continue
                q=quality[s,j,g]
                if j+1<nm and counts[s,j+1,g]>0 and quality[s,j+1,g]>q:
                    continue
                if q==0 and j+1<nm and counts[s,j+1,g]>0:
                    continue
                score=(q+0.08*counts[s,j,g])*(1+min(wait,240)/240)
                if score>best:
                    best=score
                    chosen=g
            if chosen>=0:
                result[s,j]=chosen
                last[chosen]=j
    return result

def geometry(inp,sat,node,t):
    z=np.clip(t/10,0,inp.pos.shape[-1]-1.000001)
    k=z.astype(int)
    f=(z-k)[:,None]
    d=inp.pos[sat,:,k]*(1-f)+inp.pos[sat,:,k+1]*f-inp.xyz[node]
    r=np.linalg.norm(d,axis=1)
    elevation=np.degrees(np.arcsin(np.clip(np.einsum('ij,ij->i',d,inp.up[node])/r,-1,1)))
    return r,elevation

def hearing(inp,sat,node,at,sens=-132):
    d,e=geometry(inp,sat,node,at)
    rx=29.2+gain(e,'patch','pior')-3-loss(d,923.3)
    return (e>=10)&(rx>=sens+3),rx

def network_schedule(inp,protection,contested=6,sens=-132):
    begin,channels=phases(protection)
    capacity=int((CYCLE-begin)//SENSOR_DUR)*len(channels)-contested
    groups,ranks=group_nodes(inp,capacity)
    counts,seeing=geometrical_counts(inp.w,groups,len(inp.orbit.sats),groups.max()+1,begin)
    query=np.arange(NMIN,dtype=float)*6
    points=[]
    for sat in range(len(inp.orbit.sats)):
        z=query+(4*sat+1.25)/10
        k=z.astype(int)
        f=(z-k)[:,None]
        points.append(inp.pos[sat,:,k]*(1-f)+inp.pos[sat,:,k+1]*f)
    quality=predictable_beacons(inp.w,groups,np.asarray(points),inp.xyz[inp.ntowers:],inp.up[inp.ntowers:],
                                gain(np.linspace(0,90,361),'patch','pior'),begin,groups.max()+1)
    allocation=allocate(counts,quality)
    s,j=np.where(allocation>=0)
    g=allocation[s,j]
    df=pd.DataFrame(dict(sat=s,minute=j,grupo=g,geometricos=counts[s,j,g],avisos_previstos=quality[s,j,g])).sort_values(
                    ['minute','sat']).reset_index(drop=True)
    df['session']=np.arange(len(df))
    df['t']=df.minute*CYCLE
    for q in (1,2):
        df[f'proximo_{q}_s']=df.groupby('grupo').t.shift(-q)
    opportunities=called=0
    for sat in range(len(inp.orbit.sats)):
        for group in range(groups.max()+1):
            rows=counts[sat,:,group]>0
            edges=np.flatnonzero(np.diff(np.r_[False,rows,False]))
            for lo,hi in zip(edges[::2],edges[1::2]):
                opportunities+=1
                called+=int((allocation[sat,lo:hi]==group).any())
    schedule=dict(groups=groups,ranks=ranks,begin=begin,channels=np.asarray(channels),table=df,capacity=capacity,
                  used=int((allocation>=0).sum()),visible=int(seeing.sum()),
                  oportunidades_grupos=opportunities,contatos_com_chamada=called)
    return schedule, calls(inp,schedule,sens)

def within(w,t,length):
    i=np.searchsorted(w[:,1],t,side='right')-1
    clipped=i.clip(0)
    return (i>=0)&(t+length<=w[clipped,2]),clipped

def calls(inp,schedule,sensitivity):
    """Relação de oportunidades por sensor, com recepção física de cada cópia."""
    df=schedule['table']
    grouped={int(g):o[['sat','t','session']].to_numpy() for g,o in df.groupby('grupo')}
    output=[]
    ch=schedule['channels']
    for node,group in enumerate(schedule['groups']):
        left,right=inp.geometry_bounds[node:node+2]
        local=inp.w[left:right]
        eligible=grouped.get(group,np.empty((0,3),int))
        rank=schedule['ranks'][node]
        delay=schedule['begin']+rank//len(ch)*SENSOR_DUR
        for s in range(len(inp.orbit.sats)):
            w=local[local[:,3]==s]
            sessions=eligible[eligible[:,0]==s]
            if not len(w) or not len(sessions):
                continue
            at=sessions[:,1]+delay
            ok,index=within(w,at,SENSOR_DUR)
            fs=sessions[ok]
            if not len(fs):
                continue
            n=len(fs)
            beacon_at=fs[:,1,None]+4*s+BEACON_STARTS
            ids=np.full(n*3,node+inp.ntowers,int)
            heard,power=hearing(inp,s,ids,beacon_at.ravel()+BEACON_AIR/2,sensitivity)
            heard=heard.reshape(n,3)
            output.append(np.column_stack((np.full(n,node),fs[:,2],fs[:,1],at[ok],np.full(n,ch[rank%len(ch)]),
                               heard.sum(axis=1),w[index[ok],1],w[index[ok],2],power.reshape(n,3).max(axis=1))))
    matrix=np.concatenate(output) if output else np.empty((0,9))
    ans=pd.DataFrame(matrix,columns=['node','session','start','slot','channel','beacons','aos','los','rx_aviso_dBm'])
    for c in ('node','session','channel','beacons'):
        ans[c]=ans[c].astype(int)
    return ans.sort_values(['node','start']).reset_index(drop=True)

def tower_downlink(inp,sensitivity=-132):
    """Common control train per satellite; candidate receiver assumed LR1120."""
    n=inp.ntowers
    times=np.arange(NMIN,dtype=float)*60
    out=np.zeros((len(times),n),bool)
    for sat in range(len(inp.orbit.sats)):
        pos=inp.pos[sat,:,0:-1:6].T
        for i in range(n):
            delta=pos-inp.xyz[i]
            d=np.linalg.norm(delta,axis=1)
            geom=(delta@inp.up[i])>=d*np.sin(np.radians(8))
            ix=np.flatnonzero(geom)
            if len(ix):
                t=times[ix,None]+4*sat+BEACON_STARTS
                decoded,_=hearing(inp,sat,np.full(t.size,i,int),t.ravel(),sensitivity)
                out[ix,i]|=decoded.reshape(len(ix),3).any(axis=1)
    return out

@njit(cache=True)
def allocate_towers(start,channels,seat,nt,release,expiry,los,who,focused,vis,heard,method,use_heard,nseat):
    assignment=np.full(len(start),-1,np.int32)
    used=np.zeros(NMIN,np.int32)
    demand=np.zeros(NMIN,np.int32)
    already=np.zeros(len(release),np.bool_)
    same_time=np.zeros(nt,np.bool_)
    last=-1.
    oldest=0
    cursor=0
    for s,at in enumerate(start):
        if at!=last:
            same_time[:]=False
            last=at
        while cursor<len(release) and release[cursor]<=at:
            cursor+=1
        finish=at+AIR_TOWER
        while oldest<cursor and (already[oldest] or expiry[oldest]<finish):
            oldest+=1
        if oldest==cursor:
            continue
        minute=int(at//60)
        fixed=(minute*nseat+seat[s])%nt
        pick=-1
        ready=0
        for k in range(oldest,cursor):
            node=who[k]
            if already[k] or expiry[k]<finish or same_time[node]:
                continue
            if use_heard and not heard[minute,node]:
                continue
            if finish>los[k] and (method==0 or not vis[s,node]):
                continue
            ready+=1
            if method==1 and node!=fixed:
                continue
            if pick<0 or (method==2 and not focused[pick] and focused[k]):
                pick=k
        demand[minute]=max(demand[minute],used[minute]+ready)
        if pick>=0:
            already[pick]=True
            same_time[who[pick]]=True
            used[minute]+=1
            assignment[s]=pick
    return assignment,demand,used

def tower_slots(inp,protection,method='prioridade',heard=None):
    t=inp.towers
    if protection=='R0':
        return t.copy()
    slots=np.arange(BEACON_END,TOWER_END if protection!='PF' else CYCLE,TOWER_DUR)
    channels=np.arange(3) if protection=='PT' else np.array([0])
    nseat=len(slots)*len(channels)
    start=np.repeat(np.tile(slots,NMIN),len(channels))+np.repeat(np.arange(NMIN)*CYCLE,nseat)
    start=start.astype(float)+.05
    ch=np.tile(channels,NMIN*len(slots))
    seat=np.tile(np.arange(nseat),NMIN)
    carry=method in ('fixa','convocada')
    visible=np.zeros((len(start),inp.ntowers) if carry else (0,0),dtype=bool)
    if carry:
        for node,g in t[t.tipo==0].groupby('node'):
            lower=np.searchsorted(start,g.geracao.to_numpy(),side='left')
            upper=np.searchsorted(start,g.los.to_numpy()-AIR_TOWER,side='right')
            for a,b in zip(lower,upper):
                visible[a:b,node]=True
    end=t.los.to_numpy()
    tx=t.tx.to_numpy()
    expires=tx+DAY if carry else end
    decisions,demand_peak,seats_used=allocate_towers(start,ch,seat,inp.ntowers,tx,expires,end,
                       t.node.to_numpy(dtype=int),t.local.eq('FAL').to_numpy(),visible,
                       heard if heard is not None else np.empty((0,0),bool),
                       {'prioridade':0,'fixa':1,'convocada':2}[method],heard is not None,nseat)
    rows=np.flatnonzero(decisions>=0)
    v=t.iloc[decisions[rows]].copy()
    v['tx']=start[rows]
    v['channel']=ch[rows]
    v=v.reset_index(drop=True)
    if carry:
        use=np.flatnonzero(demand_peak|seats_used)
        v.attrs['minutos']=pd.DataFrame(dict(minuto=use,demanda_pico=demand_peak[use],
                                  vagas=nseat,usadas=seats_used[use]))
    return v

def random_nodes(inp,seed,p,protection='R0',payload=7):
    rng=timed(seed)
    w=inp.w
    choose=rng.random(len(w))<p
    w=w[choose]
    duration=toa(BY['AU915_SF12_BW125'],payload+13)
    tx=w[:,1]+rng.random(len(w))*np.maximum(0,w[:,2]-w[:,1]-duration)
    channels=np.arange(3)
    if protection!='R0':
        begin,channels=phases(protection)

        phase=tx%60
        tx=tx-phase+begin+phase/60*(60-begin-duration-.06)
    keep=(tx>=w[:,1])&(tx+duration<=w[:,2])
    if protection!='R0':
        phase=tx%60
        keep&=(phase>=begin)&(phase+duration<=60-GUARD)
    return pd.DataFrame(dict(tx=tx[keep],node=w[keep,0],channel=rng.choice(channels,keep.sum()),
                             generated=int(choose.sum()),slot=-1)),int(choose.sum())

def coordinated(inp,schedule,assign,policy,seed,ppm=0,rec='B',payload=7):
    rng=timed(seed)
    if assign.empty:
        return pd.DataFrame(columns=['tx','node','channel','slot','session']),None,None
    sensed=assign.copy()
    n=len(inp.sensors)
    listening=np.zeros((n,2))
    recover=[]
    status=np.ones(len(sensed),bool)
    if policy!='S3':
        prediction_bias=timed(seed+103).uniform(-1,1,n)
        for node,loc in sensed.groupby('node',sort=False):
            broken=None
            last_scan=None
            missed=0
            a,b=inp.geometry_bounds[node:node+2]
            geometry_windows=inp.w[a:b]
            starts=geometry_windows[:,1]
            durations=geometry_windows[:,2]-starts
            for i,start,heard,aos,los in zip(loc.index,loc.start,loc.beacons,loc.aos,loc.los):
                acquired=heard>0
                if broken is None:
                    listening[node,0]+=12
                elif rec=='A' and missed==1:

                    listening[node,1]+=12
                else:
                    wait=(starts>last_scan)&(starts<=start)
                    if rec=='C':
                        listening[node,1]+=max(los-aos,durations[wait].sum())
                    else:
                        listening[node,1]+=30*max(1,wait.sum())
                        prediction_error=prediction_bias[node]*(start%(7*DAY))/DAY*5

                        acquired &= abs(prediction_error)<=9.
                if acquired:
                    if broken is not None:
                        recover.append((node,broken,start,start-broken,False))
                    broken=None
                    missed=0
                else:
                    status[i]=False
                    if broken is None:
                        broken=start
                    missed+=1
                last_scan=start
            if broken is not None:
                recover.append((node,broken,END,END-broken,True))
    chosen=sensed[status].copy()
    if policy=='S1':
        choice=rng.integers(0,schedule['capacity'],len(chosen))
        nc=len(schedule['channels'])
        chosen['slot']=chosen.start+schedule['begin']+(choice//nc)*SENSOR_DUR
        chosen['channel']=schedule['channels'][choice%nc]
    sf=chosen.node.to_numpy()
    air=toa(BY['AU915_SF12_BW125'],payload+13)
    drift_clock=rng.uniform(-1,1,n)[sf]
    if policy=='S3':

        age=np.mod(chosen.slot.to_numpy(),3600)
        days=np.mod(chosen.slot.to_numpy(),7*DAY)/DAY
        forecast_error=rng.uniform(-1,1,n)[sf]*days*5
        eligible=(chosen.slot.to_numpy()>=chosen.aos.to_numpy()+np.maximum(0,forecast_error))&(
            chosen.slot.to_numpy()+SENSOR_DUR<=chosen.los.to_numpy()+np.minimum(0,forecast_error))
    else:
        age=chosen.slot.to_numpy()-chosen.start.to_numpy()
        eligible=np.ones(len(chosen),bool)
    drift=drift_clock*age*ppm*1e-6
    offset=(SENSOR_DUR-air)/2
    guard_ok=age*ppm*1e-6+GUARD<=offset
    sent=chosen.slot.to_numpy()+offset+drift
    within_slot=(sent>=chosen.slot)&(sent+air<=chosen.slot+SENSOR_DUR)
    mask=eligible&guard_ok&within_slot
    chosen['tx']=sent
    listening=pd.DataFrame(dict(node=np.arange(n),aviso_s=listening[:,0],recuperacao_s=listening[:,1]))
    summary=dict(chamadas=len(assign),ouviu=int(status.sum()),geradas=len(chosen),fora_vaga=int((mask&~within_slot).sum()),
                 fora_vaga_antes_da_guarda=int((~within_slot&eligible).sum()),bloqueadas_guarda=int((~guard_ok).sum()),bloqueadas_previsao=int((~eligible).sum()))
    return chosen[mask],(listening,pd.DataFrame(recover,columns=['node','perda_s','recuperado_s','tempo_s','censurado'])),summary

def evaluate(inp,towers,sensors,seed,payload=7,freq=915,sf=12,protection='R0'):
    settings=Setting(freq,sf)
    nt=len(towers)
    t=np.r_[towers.tx,sensors.tx].astype(float)
    ids=np.r_[towers.node,sensors.node+inp.ntowers].astype(int)
    channels=np.r_[towers.channel,sensors.channel].astype(int)
    is_tower=np.arange(len(t))<nt
    if protection=='PF':
        assert (channels[:nt]==0).all() and (channels[nt:]!=0).all()
    elif protection in ('PT','PTF'):
        assert (((t[:nt]%60)+AIR_TOWER)<=TOWER_END+1e-10).all()
        if len(sensors):
            assert (t[nt:]%60>=TOWER_END).all()
    mode=BY['AU915_SF12_BW125'] if sf==12 else BY['UHF401_SF10_BW125']
    air=toa(mode,payload+13)
    shift=np.where(is_tower,0,(air-toa(mode,24))/2)
    recv=np.zeros(len(t),bool)
    cases=np.full(len(t),-1,dtype=int)
    first=np.full(len(t),np.inf)
    nr=np.zeros(len(t),int)
    collisions=np.zeros(len(t),bool)
    for sat in range(len(inp.orbit.sats)):
        visible,rx,p,*_=inp.columns(settings,t+shift,ids,sat,is_tower)
        idx=np.flatnonzero(visible)
        arrival=rx[0]-shift[idx]
        duration=np.where(is_tower[idx],AIR_TOWER,air)
        tx=inp.towers.tx
        coins=np.r_[timed(SEED+31+sat).random(len(tx))[towers.orig.to_numpy(dtype=int)],
                    timed(seed+31+sat).random(len(t)-nt)]
        outcome=reception((arrival,arrival+duration,*rx[2:],coins[idx]<p),channels[idx],settings)
        ok=outcome==7
        cases[idx]=np.maximum(cases[idx],outcome)
        collisions[idx]|=np.isin(outcome,(3,5))
        recv[idx[ok]]=True
        first[idx[ok]]=np.minimum(first[idx[ok]],arrival[ok]+duration[ok])
        nr[idx[ok]]+=1

    return recv,cases,first,collisions,nr
