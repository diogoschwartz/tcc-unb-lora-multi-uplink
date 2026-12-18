from pathlib import Path
import sys
import numpy as np
import pandas as pd
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent/'cerrado'))
from simulacao import *

inp=OrbitInput('crescimento',3000,1,10)
cfg=Setting(915,12)
rows=[]
for i in (0,1):
    s=SEED+7919*i
    msg=summary_traffic(inp,s,toa(BY['AU915_SF12_BW125'],24))
    r,*_=next(receive_set(inp,cfg,msg,s,params(inp,3000,cfg,i,'validacao'),False,False))
    assert r['mensagens_unicas_a_bordo']==(37292,37069)[i]
    assert r['health_FAL_ok']==(126,127)[i]
    rows.append(r)
    idle=tuple(np.array([],dtype=x.dtype) for x in msg[:5])+(0,0,0)
    r,*_=next(receive_set(inp,cfg,idle,s,params(inp,3000,cfg,i,'R0'),False,False))
    assert round(100*r['health_FAL_ok']/r['health_FAL_total'],1)==86.8
    assert round(100*r['health_ok']/r['health_total'],1)==84.3
    rows.append(r)
rx=loss(np.array([550.]),923.3)[0]
expected=32.44778+20*np.log10(550)+20*np.log10(923.3)
assert abs(rx-expected)<.5
pd.DataFrame(rows).to_csv(ROOT/'validacao-base.csv',index=False)
print('Reproduções 37.292 e 37.069; R0 FAL 86,8%, rede 84,3%; FSPL 550 km, 923,3 MHz:',rx)
