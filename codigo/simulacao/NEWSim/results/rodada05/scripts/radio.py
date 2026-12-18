"""Parâmetros e políticas de enlace exclusivos da Rodada 05."""
from dataclasses import dataclass,replace
from itertools import product
from pathlib import Path
import sys

import numpy as np
import pandas as pd

OUT=Path(__file__).resolve().parents[1]
PACK=OUT.parents[1]/'Perceive-Rodada05'
sys.path.insert(0,str(OUT.parent/'rodada04/scripts'))
from modelo import (CATALOG,COORDS,START,DAYS,DAY,END,SEED,C,TS,Orbit,make,architectures,
                    ground,clock,state,slant,loss,gain,site_ground,episodes,union,stats,physical_sso)

STAMP=pd.Timestamp.now(tz='UTC').isoformat()
RATES=np.array([100,200,250,275,300,320])
RATE=pd.read_csv(PACK/'dados_bancada/pdr_by_abs_rate_bin.csv')
P_RATE=RATE.channel_N_rx.to_numpy()/RATE.channel_N_tx.to_numpy()
HIL=pd.read_csv(PACK/'dados_bancada/pdr_perda_relativa.csv')
L_BINS=np.array([2,4,6,8,10,13])
P_LOSS=np.r_[HIL.recebidos.to_numpy()/HIL.tentativas.to_numpy(),0.]
RX125={7:-125,8:-127,9:-130.5,10:-133.5,11:-136,12:-139}
SENS_SX={k:v-2 for k,v in RX125.items()}
D2=16*48
D3=32*48

@dataclass(frozen=True)
class Mode:
    key:str
    f:float
    sf:int
    bw:int
    sens:float
    dr:str
    max0:int | None
    max1:int | None
    fhss:str=''
    hypothesis:str=''
    alt_sens:float | None=None

def modes():
    yield Mode('bancada_868_SF12',868.1,12,125000,-139,'EU ref.',None,None)
    for sf in range(7,13):
        i=12-sf
        yield Mode(f'AU915_SF{sf}_BW125',915.,sf,125000,RX125[sf],f'DR{i}',
                   (51,51,51,115,242,242)[i],(None,None,11,53,125,242)[i],
                   hypothesis='WM1302; SF8–SF11 derivados de SX1302 +2 dB')
    for sf in range(8,13):
        yield Mode(f'LoRa915_SF{sf}_BW500',915.,sf,500000,RX125[sf]+6,
                   'DR6' if sf==8 else 'fora AU915 UL',242 if sf==8 else None,242 if sf==8 else None,
                   hypothesis='Piora de 6 dB em 500 kHz; LS300 confirma largura, SF exato não atribuído')
    yield Mode('LRFHSS_DR7_CR13',915.,0,1523000,-137,'DR7',50,50,'CR13','condicional ao receptor')
    yield Mode('LRFHSS_CR23_fisico',915.,0,1523000,-137,'fora AU915 UL',None,None,'CR23','condicional ao receptor')
    for sf in range(7,13):
        yield Mode(f'UHF401_SF{sf}_BW125',401.5,sf,125000,RX125[sf],'sem perfil AU915',None,None,
                   hypothesis='Forma LS300 e sensibilidade WM1302 extrapoladas para 401,5 MHz')
    for sf in range(9,12):

        yield Mode(f'UHF401_SF{sf}_BW250',401.5,sf,250000,RX125[sf]+3,
                   'sem perfil AU915',None,None,hypothesis='BW250 +3 dB; SX1302 SF9/250 −126,5 dBm documentado',
                   alt_sens=-126.5 if sf==9 else None)

MODES=tuple(modes())
BY={m.key:m for m in MODES}

@dataclass(frozen=True)
class Policy:
    model:str='semtech'
    ant:str='patch'
    cut:str='pior'
    pol:str='RHCP'
    power:float=22
    gain:float=8
    floor:int=10
    ppm:int=0
    snr:float=-22.8
    mapping:str='condicional'
    dwell:bool=False
    sensitivity:float | None=None
    fhss_p:float=.93

def toa(mode,physical):
    if mode.fhss:
        y={ 'CR13':(1.868,4.121),'CR23':(1.051,2.178)}[mode.fhss]
        return y[0]+(physical-20)*(y[1]-y[0])/44
    sym=2**mode.sf/mode.bw
    block=np.ceil((8*physical-4*mode.sf+44)/(4*(mode.sf-2*(sym>=.016))))
    return (20.25+5*max(0,block))*sym

def nominal(mode):
    return Policy('medido' if mode.sf==12 and mode.bw==125000 else 'semtech',
                  power=14 if mode.f==868.1 else 22)

def rate_limit(mode,policy):
    if mode.fhss:
        return 300.
    if mode.sf==12 and mode.bw==125000 and policy.model=='medido':

        return 275.
    return .1*mode.bw**2/4**mode.sf

def dap(mode):
    return 'condicional ao receptor' if mode.fhss else ('HIL SF12/125'
           if mode.sf==12 and mode.bw==125000 else 'sem calibração HIL')

def compliant(mode,policy,application=50):
    if not policy.dwell or mode.f!=915:
        return True
    if mode.fhss:
        return mode.dr=='DR7' and application<=50
    if not mode.dr.startswith('DR'):
        return toa(mode,application+13)<=.4
    return mode.max1 is not None and application<=mode.max1 and toa(mode,application+13)<=.4

def margin(mode,policy,d,e,rate):
    p=3 if policy.ant=='patch' and policy.pol=='RHCP' else 6
    penalty=np.clip((rate-100)/200,0,1)*1.5 if mode.fhss else 0
    sens=policy.sensitivity if policy.sensitivity is not None else mode.sens
    return policy.power+policy.gain+gain(e,policy.ant,policy.cut)-p-loss(d,mode.f)-sens-penalty

def probability(mode,policy,m,rr):
    if mode.fhss:
        return np.full(m.shape,policy.fhss_p)
    if mode.sf!=12 or mode.bw!=125000:
        return np.ones(m.shape)
    p1=P_LOSS[np.searchsorted(L_BINS,-9.4-(policy.snr+m),side='right')]
    p2=P_RATE[np.searchsorted(RATES,rr,side='right')]
    if policy.mapping=='mínimo':
        return np.minimum(p1,p2)
    if policy.mapping=='produto':
        return p1*p2
    if policy.mapping=='frechet_inferior':
        return np.maximum(0,p1+p2-1)
    return np.where(rr<275,p1,np.minimum(p2,1/9))

def evaluations(mode,policy,d,v,e,a):
    scale=mode.f*1e6/C
    rr=np.abs(a)*scale
    m=margin(mode,policy,d,e,rr)
    offset=np.abs(v)*scale+policy.ppm*mode.f
    limit=rate_limit(mode,policy)
    hard=300 if (mode.sf==12 and mode.bw==125000 and policy.model=='medido') else limit
    static_limit=min(mode.bw/4,38300) if mode.fhss else mode.bw/4
    eligible=(e>=policy.floor)&(m>=3)&(offset<=static_limit)&(rr<hard)&compliant(mode,policy)
    p=np.where(eligible,probability(mode,policy,m,rr),0)
    return eligible&(p>0),p,m,rr,offset

def static_mask(mode,policy,h):
    el=np.linspace(policy.floor,90,8001)
    m=margin(mode,policy,slant(h,el),el,0)
    ok=el[m>=3]
    return (float(ok[0]),float(ok[-1])) if len(ok) else (np.nan,np.nan)

def write(rows,name):
    path=OUT/name
    tmp=path.with_name(path.name+'.tmp')
    pd.DataFrame(rows).assign(versao_script='rodada05-1.0',executado_utc=STAMP).to_csv(
        tmp,index=False,float_format='%.6f')
    tmp.replace(path)

def windows(mask,t):
    l,r=episodes(mask,t,60)
    return l,r
