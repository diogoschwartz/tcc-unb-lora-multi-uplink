"""Modelos de enlace e órbitas da rodada 04; parâmetros da especificação."""
from dataclasses import dataclass
from pathlib import Path
from itertools import product
from functools import lru_cache
import sys

import numpy as np
import pandas as pd

OUT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(OUT.parent/'rodada03/scripts'),str(OUT.parents[1]/'scripts')]
from rodada import ecef, site_ground, physical_sso, slant, loss, episodes, clipped_windows
from executar import CATALOG, COORDS, START, DAYS, DAY, TimeGrid, stats, union, C, TS
from enlace import EDGES, PDR as HIL

END=DAYS*DAY
SEED=20261127
STAMP=pd.Timestamp.now(tz='UTC').isoformat()
ANGLE=pd.read_csv(OUT/'fontes/ls300-rhcp-915-digitalizado.csv')
LOSS_BINS=np.array([2,4,6,8,10,13])
LOSS_P=np.array([144/156,54/59,40/42,41/42,35/48,24/34,0.])
RX125={10:-135.5,11:-138.,12:-141.}
POL=('RHCP','linear')

def write(rows,name):
    path=OUT/name
    tmp=path.with_name(path.name+'.tmp')
    pd.DataFrame(rows).assign(versao='rodada04-1.0',execucao_utc=STAMP).to_csv(tmp,index=False,float_format='%.6f')
    tmp.replace(path)

@dataclass(frozen=True)
class Link:
    id:str
    freq:float
    sf:int
    bw:int
    tx:float
    sens:float
    ant:str='patch'
    pol:str='RHCP'
    model:str='medido'

    @property
    def key(self):
        return f'{self.id}-{self.tx:g}dBm-SF{self.sf}-{self.sens:g}-{self.ant}-{self.pol}-{self.model}'

def airtime(link,payload):
    if link.id=='P3':

        return 2*.233472+np.ceil((payload+13+3)/4)*.1024
    sf,bw=link.sf,link.bw
    symbol=2**sf/bw
    encoded = np.ceil((8*(payload+13)-4*sf+44)/(4*(sf-2*(symbol>=.016))))
    return (12.25+8+5*max(0,encoded))*symbol

def threshold(link):
    if link.id=='P3':
        return 300.
    if link.model=='medido':
        return 275*link.freq/868.1
    return .1*(link.bw/2**link.sf)**2

def gain(el,ant,side='pior'):
    t=90-np.clip(el,0,90)
    if ant=='vertical':
        rad=np.deg2rad(t)
        ratio=np.divide(np.cos(np.pi/2*np.cos(rad)),np.sin(rad),out=np.zeros_like(rad),
                        where=np.sin(rad)>1e-10)
        return 2.15+20*np.log10(np.maximum(ratio,1e-8))
    pos=np.interp(t,ANGLE.theta_deg,ANGLE.ganho_dbic)
    neg=np.interp(-t,ANGLE.theta_deg,ANGLE.ganho_dbic)
    return pos if side=='positivo' else neg if side=='negativo' else np.minimum(pos,neg)

def losses(link):

    return 3 if link.ant=='patch' and link.pol=='RHCP' else 6

def margin(link,d,el,rate=0,side='pior'):
    penalty=np.clip((rate-100)/200,0,1)*1.5 if link.id=='P3' else 0
    return link.tx+gain(el,link.ant,side)+8-losses(link)-loss(d,link.freq)-link.sens-penalty

def mask(link,alt,side='pior'):
    el=np.linspace(0,90,9001)
    m=margin(link,slant(alt,el),el,side=side)
    feasible=el[m>=3]
    return (float(feasible[0]),float(feasible[-1])) if len(feasible) else (np.nan,np.nan)

def probability(link,m,rate):
    if link.id=='P3':

        return np.full(m.shape,.90)
    snr=-22.8+m
    equiv_loss=-9.5-snr
    empirical=LOSS_P[np.searchsorted(LOSS_BINS,equiv_loss,side='right')]

    if link.id in ('P0','P1','P4') and link.sf==12 and link.bw==125000:
        empirical=np.minimum(empirical,HIL[np.searchsorted(EDGES,rate*868.1/link.freq,side='right')])
    return empirical

def evaluate(link,d,v,e,a,floor=5):
    rate=a*link.freq*1e6/C
    shift=np.abs(v)*link.freq*1e6/C
    m=margin(link,d,e,rate)

    limit=30000 if link.id=='P3' else (20000 if link.bw==125000 else 80000)
    good=(e>=floor)&(m>=3)&(rate<threshold(link))&(shift<=limit)
    return good, np.where(good,probability(link,m,rate),0),m

def designs():
    rows=[Link('P0',868.1,12,125000,14,-139)]
    for p in (19.1,22):
        rows.append(Link('P1',915,12,125000,p,-139))
        for sf in (10,11,12):
            rows.append(Link('P1',915,sf,125000,p,RX125[sf]))
            rows.append(Link('P2',915,sf,500000,p,RX125[sf]+6,model='semtech'))
    rows.extend(Link('P3',923.2,0,0,p,-137,model='deriva_lr_fhss') for p in (22,30))
    for p,sf in product((22,27),(10,11,12)):
        rows.append(Link('P4',401.5,sf,125000,p,RX125[sf]))
    for x in rows:
        modes=('medido','semtech') if x.id in ('P1','P4') else (x.model,)
        ants=('patch','vertical') if x.id in ('P1','P4') else ('patch',)
        for model,ant,pol in product(modes,ants,POL):
            yield Link(x.id,x.freq,x.sf,x.bw,x.tx,x.sens,ant,pol,model)

P0=Link('P0',868.1,12,125000,14,-139)
P1=Link('P1',915,12,125000,19.1,-139,pol='linear')
P2=Link('P2',915,12,500000,22,-135,model='semtech')
P3=Link('P3',923.2,0,0,22,-137,model='deriva_lr_fhss')
P4=Link('P4',401.5,12,125000,22,-141)
BASE=(P1,P3,P4)
ALT=(400,460,500,550,600)

@dataclass(frozen=True)
class Orbit:
    name:str
    group:str
    sats:tuple
    planes:int
    separation:float | None

def make(name,group,alt,inc,counts,sep=0):
    sats=tuple((alt,inc,j*sep,360*k/size) for j,size in enumerate(counts) for k in range(size))
    return Orbit(name,group,sats,len(counts),sep)

def architectures():
    for h in (500,550,600):
        for n in (1,2,3,6) if h!=600 else (1,):
            yield make(f'SSO{h}_N{n}P1','SSO único',h,physical_sso(h),(n,))
        if h==600:
            continue
        for separation in (30,45,60,90):
            for counts in ((1,1),(2,1),(1,1,1),(3,3),(2,2,2)):
                n,p=sum(counts),len(counts)
                yield make(f'SSO{h}_N{n}P{p}_R{separation}','SSO distribuída',h,physical_sso(h),counts,separation)
    for inclination in (45,53,51.6):
        h=400 if inclination==51.6 else 550
        for n in (1,2,3):
            yield make(f'MEDIA{inclination:g}_N{n}','ISS referência' if inclination==51.6 else 'inclinação média',
                       h,inclination,(n,))
    for n in (1,2):
        sso=make('','',550,physical_sso(550),(1,)*n,45)
        yield Orbit(f'HIB{n}SSO1M','híbrida',sso.sats+((550,45.,90.,0.),),n+1,None)
    yield make('REG12','teto regional',400,25.,(3,3,3,3),90)

@lru_cache(maxsize=3)
def clock(step=10):
    return TimeGrid(START,DAYS,step)

@lru_cache(maxsize=24)
def state(step,key):
    g=clock(step)
    return ecef(g,g.satellite(*key))

def ground(step,key,coords):
    d,v,e=site_ground(state(step,key),coords)
    return d,v,e,np.abs(np.gradient(v,step,edge_order=2))

def measure(orbit,coords,link,step=10):
    g=clock(step)
    t=g.times
    args=[ground(step,key,coords) for key in orbit.sats]
    distance,v,e,a=np.stack(args,axis=1)
    useful,p,mar=evaluate(link,distance,v,e,a)
    rate=a*link.freq*1e6/C
    return t,distance,e,rate,useful,p,mar

def reduce(orbit,link,coords=COORDS,step=10):
    t,d,e,rate,valid,prob,m=measure(orbit,coords,link,step)
    l,r=episodes(valid.any(axis=0),t,60)
    geol,geor=episodes((e>=5).any(axis=0),t)
    geo=stats(np.column_stack((t[geol],t[geor])))
    useful=stats(np.column_stack((t[l],t[r])))
    sat=np.argmin(np.where(valid,d,np.inf),axis=0)
    middle=(l+r-1)//2
    confidence=prob[sat[middle],middle]

    air=airtime(link,50)
    duration=t[r]-t[l]
    one_capacity=50*confidence.sum()/DAYS
    full_capacity=50*np.sum(np.floor(duration/air)*confidence)/DAYS
    info=dict(arquitetura=orbit.name,classe=orbit.group,link=link.id,perfil=link.key,
              freq_mhz=link.freq,sf=link.sf,bw_hz=link.bw,tx_dbm=link.tx,sens_dbm=link.sens,
              polarizacao_sat=link.pol,antena=link.ant,regra_doppler=link.model,
              alt_km=orbit.sats[0][0],inclinacao=orbit.sats[0][1],
              altura_inclinacao_por_sat='|'.join(f'{x[0]:g}/{x[1]:.6g}' for x in orbit.sats),
              raan_anomalia_por_sat='|'.join(f'{x[2]:g}/{x[3]:g}' for x in orbit.sats),
              satelites=len(orbit.sats),planos=orbit.planes,delta_raan_deg=orbit.separation,
              limite_doppler_hz_s=threshold(link),pdr_condicional=confidence.mean() if len(confidence) else np.nan,
              min_uteis_dia=duration.sum()/60/DAYS,toa_50B_s=air,
              bytes_um_quadro_dia=one_capacity,bytes_continuo_dia=full_capacity,
              fracao_acima_limite=((rate>=threshold(link))&(e>=5)).sum()/max(1,(e>=5).sum()),
              origem='SGP4, FCC 6477830 p.4, parâmetros da especificação, tabela HIL transcrita')
    info.update({f'geo_{k}':x for k,x in geo.items()})
    info.update({f'util_{k}':x for k,x in useful.items()})
    return info
