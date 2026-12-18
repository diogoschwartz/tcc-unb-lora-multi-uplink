"""Amostra em área equivalente e calcula janelas individuais em órbitas da R05."""
from pathlib import Path
from io import BytesIO
from zipfile import ZipFile
import json
import sys

import numpy as np
import pandas as pd
from numba import njit, prange
from scipy.stats import qmc
from skyfield.api import wgs84
from shapely import contains_xy, make_valid, union_all
from shapely.geometry import shape, mapping
from shapely.ops import transform
from pyproj import Transformer, CRS
import shapefile

ROOT = Path(__file__).resolve().parent
DATA = ROOT / 'dados'
R05 = ROOT.parents[1] / 'rodada05'
sys.path.insert(0, str(R05 / 'scripts'))
from rede05 import selections, state, COORDS, END, SEED, BRAZIL, site_coords

SHAPE_URL='https://geoftp.ibge.gov.br/informacoes_ambientais/estudos_ambientais/biomas/vetores/Biomas_250mil.zip'
VEG_URL='https://geoftp.ibge.gov.br/informacoes_ambientais/vegetacao/vetores/escala_250_mil/versao_2025/vege_area.zip'
LAEA=CRS.from_proj4('+proj=laea +lat_0=-15 +lon_0=-48 +datum=WGS84 +units=m')
TO=Transformer.from_crs(4674,LAEA,always_xy=True)
BACK=Transformer.from_crs(LAEA,4326,always_xy=True)

def sample(seed):
    with ZipFile(DATA/'Biomas_250mil.zip') as z:
        def read(ext):
            return BytesIO(z.read(f'lm_bioma_250.{ext}'))
        source=shapefile.Reader(shp=read('shp'),shx=read('shx'),dbf=read('dbf'),encoding='latin1')
        features=[make_valid(shape(r.shape.__geo_interface__)) for r in source.iterShapeRecords()
                  if 'cerrado' in '|'.join(map(str,r.record)).casefold()]
    boundary=union_all(features)
    area=transform(TO.transform,boundary)
    west,south,east,north=area.bounds
    xy=qmc.scale(qmc.Sobol(2,scramble=True,seed=seed).random_base2(17),(west,south),(east,north))
    xy=xy[contains_xy(area,xy[:,0],xy[:,1])][:20000]
    assert len(xy)==20000
    lon,lat=BACK.transform(xy[:,0],xy[:,1])
    return pd.DataFrame(dict(id=np.arange(len(lat)),lat=lat,lon=lon,alt_m=0)),boundary,area.area/1e6

def vectors(lat,lon,alt):
    xyz=wgs84.latlon(lat,lon,elevation_m=alt).itrs_xyz.km.T.copy()
    p,q=np.radians(lat),np.radians(lon)
    up=np.column_stack((np.cos(p)*np.cos(q),np.cos(p)*np.sin(q),np.sin(p)))
    return xyz,up

@njit(cache=True)
def above(xyz,up,p,k,el):
    x=p[k,0]-xyz[0]
    y=p[k,1]-xyz[1]
    z=p[k,2]-xyz[2]
    dot=up[0]*x+up[1]*y+up[2]*z
    return dot>0 and dot*dot>=el*el*(x*x+y*y+z*z)

@njit(cache=True,parallel=True)
def all_windows(xyz,up,p,candidates,limit):
    n=len(xyz)
    a=np.zeros((n,300),np.int32)
    b=np.zeros_like(a)
    for j in prange(n):
        node=xyz[j]
        normal=up[j]
        left=-1
        last=-1
        count=0
        for k in candidates:
            if left>=0 and k-last>3:
                while last<len(p)-1 and above(node,normal,p,last,limit):
                    last+=1
                if count<300:
                    a[j,count],b[j,count]=left*10,last*10
                count+=1
                left=-1
            ok=above(node,normal,p,k,limit)
            if ok and left<0:
                left=k
                while left>0 and above(node,normal,p,left-1,limit):
                    left-=1
            if not ok and left>=0:
                right=last+1
                while right<k and above(node,normal,p,right,limit):
                    right+=1
                if count<300:
                    a[j,count],b[j,count]=left*10,right*10
                count+=1
                left=-1
            last=k
        if left>=0:
            right=last
            while right<len(p)-1 and above(node,normal,p,right,limit):
                right+=1
            if count<300:
                a[j,count],b[j,count]=left*10,right*10
            count+=1
        if count>300:
            a[j,0]=-1
    return a,b

def geometry(nodes,orbit,label,suffix=''):
    xyz,up=vectors(nodes.lat.to_numpy(),nodes.lon.to_numpy(),nodes.alt_m.to_numpy())
    parts=[]
    center=np.array(vectors(np.array([-15.]),np.array([-48.]),np.array([0.]))[1][0])
    for i,key in enumerate(orbit.sats):
        pos=state(10,key)[0].T.copy()
        c=np.arange(0,len(pos),3,dtype=np.int32)
        c=c[(pos[c]@center)>np.linalg.norm(pos[c],axis=1)*np.cos(np.radians(35.))]

        a,b=all_windows(xyz,up,pos,c,np.sin(np.radians(10.)))
        assert not (a[:,0]<0).any()
        node,idx=np.where(b>a)

        starts=c[np.r_[True,np.diff(c)>3]]*10
        ao=a[node,idx]
        los=b[node,idx]
        pid=np.maximum(0,np.searchsorted(starts,ao+30,side='right')-1)
        parts.append(np.column_stack((node,ao,los,np.full(len(node),i),pid)).astype(np.int32))
        print(label,suffix,'sat',i,len(node),flush=True)
    entries=np.concatenate(parts)
    entries=entries[np.lexsort((entries[:,1],entries[:,0]))]
    np.savez_compressed(DATA/f'janelas-{label}{suffix}.npz',windows=entries)

def main():
    nodes,boundary,area=sample(SEED)
    nodes.to_csv(DATA/'sensores.csv',index=False,float_format='%.8f')
    second,_,_=sample(SEED+1)
    second.iloc[:3000].to_csv(DATA/'sensores-realizacao2.csv',index=False,float_format='%.8f')
    (DATA/'cerrado.geojson').write_text(json.dumps(mapping(boundary),separators=(',',':')))
    coords=pd.DataFrame([dict(id=s['id'],lat=site_coords(s)[0],lon=site_coords(s)[1],alt_m=site_coords(s)[2]) for s in BRAZIL])
    coords.to_csv(DATA/'torres-41.csv',index=False)
    (DATA/'amostragem.json').write_text(json.dumps(dict(area_IBGE_km2=1984554,area_poligono_LAEA_km2=area,
        fontes=dict(poligono=SHAPE_URL,vegetacao=VEG_URL),proj=LAEA.to_string(),semente=SEED,
        metodo='Sobol embaralhada com rejeição no polígono e prefixos aninhados em 200, 3000 e 20000'),indent=2))
    for label,orbit,_,_ in selections():
        if label in ('demonstrador','crescimento'):
            geometry(nodes,orbit,label)
            geometry(second.iloc[:3000],orbit,label,'-r2')

if __name__=='__main__':
    main()
