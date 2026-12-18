"""Auditoria, geometria FAL e grade Walker com retomada por grupo orbital."""
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
from hashlib import sha256
from importlib.metadata import version
from itertools import product
from pathlib import Path
import json
import os
import platform
import sys

import numpy as np
import pandas as pd
from skyfield.api import EarthSatellite

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'simulator'))
from orbita import C, DAY, DAYS, MASKS, START, TS, TimeGrid, stats, union, utc

OUTPUT = ROOT/'results'
VERSION = 'newsim-1.0'
STAMP = pd.Timestamp.now(tz='UTC').isoformat()
INPUT = ROOT/'torres-estudo-perceive-final.json'
CATALOG = json.loads(INPUT.read_text())
SITE, = [item for item in CATALOG['sites'] if item.get('is_study_focus')]
assert SITE['id']=='FAL'
COORDS = tuple(SITE[field] for field in ('latitude','longitude','elevation_m'))
ALT = (350,400,500,600)
INC = (15,20,25,30,51.6,97.5)
CORE = ((1,1),(3,1),(6,2),(12,3))
ALL = ((1,1),(3,1),(3,3),(6,1),(6,2),(6,3),(12,3),(12,4),(12,6))
COLS = ('aos_s','los_s','elevacao_max_graus','distancia_min_km','vel_radial_abs_max_km_s',
        'acc_radial_abs_max_km_s2','tempo_taxa_ge250_s','tempo_taxa_ge275_s','tempo_taxa_ge300_s')


def csv(frame, destination):
    temp = destination.with_name(destination.name+'.tmp')
    frame.assign(versao_script=VERSION,executado_utc=STAMP).to_csv(
        temp,index=False,float_format='%.6f',compression='gzip' if destination.suffix=='.gz' else None)
    temp.replace(destination)


def dump(value, path):
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2,default=lambda v:v.item())+'\n')


def historical():
    path=ROOT.parent/'dados/alfacrux_gp_history.json'
    entries=json.loads(path.read_text())
    models=[EarthSatellite(o['TLE_LINE1'],o['TLE_LINE2'],'AlfaCrux',TS).model for o in entries]
    models.sort(key=lambda sat:sat.jdsatepoch+sat.jdsatepochF)
    start=datetime(2023,6,1,tzinfo=timezone.utc).timestamp()
    grid=TimeGrid(start,15)
    rows=grid.contacts(grid.ground(models,(-15.7649,-47.8726,1035)),(5,))[5]
    data=pd.DataFrame(rows,columns=COLS)
    data['aos_utc']=[utc(start+s) for s in data.aos_s]
    data['los_utc']=[utc(start+s) for s in data.los_s]
    data['duracao_s']=data.los_s-data.aos_s
    data['taxa_abs_max_hz_s']=data.acc_radial_abs_max_km_s2*868.1e6/C
    data['doppler_abs_max_hz']=data.vel_radial_abs_max_km_s*868.1e6/C
    calc=dict(passagens=len(data), duracao_mediana_s=data.duracao_s.median(),
              duracao_media_s=data.duracao_s.mean(),min_aos_aos_min=data.aos_s.diff().min()/60,
              min_los_aos_min=(data.aos_s-data.los_s.shift()).min()/60,
              taxa_mediana_pico_hz_s=data.taxa_abs_max_hz_s.median(),
              taxa_max_hz_s=data.taxa_abs_max_hz_s.max(),
              passagens_acima_275=(data.tempo_taxa_ge275_s>0).sum(),
              fracao_acima_275=data.tempo_taxa_ge275_s.sum()/data.duracao_s.sum())
    reference=dict(passagens=44,duracao_mediana_s=443,duracao_media_s=419,
                   min_los_aos_min=86.1,taxa_mediana_pico_hz_s=142,taxa_max_hz_s=334)
    trans=dict(tles=len(entries),source='Space-Track GP History, NORAD 52160',sha256=sha256(path.read_bytes()).hexdigest())
    if len(data)!=44:
        raise ValueError(f"Referência AlfaCrux: {len(data)} passagens")
    csv(data,OUTPUT/'parte0-alfacrux.csv')
    dump(dict(referencia=reference,calculado=calc,historico=trans),OUTPUT/'parte0-referencia.json')
    install=Path.home()/'simulacaoTCC'
    dump(dict(sistema=platform.platform(),python=platform.python_version(),
              versoes={k:version(k) for k in ('numpy','scipy','pandas','skyfield','sgp4')},
              ambiente=(install/'docs/versoes.txt').read_text(),
              tutoriais={name:'Simulation time limit reached -- at t=750s' in
                         (OUTPUT/f'parte0-tutorial-{name}.log').read_text() for name in ('simples','constelacao')},
              nota='Testes de execução Custom PHY/KiWan; não são validação Classe A nem HIL.',
              propagador='SGP4 WGS72; estação WGS84; TEME para PEF com GMST1982; movimento polar omitido.'),
         OUTPUT/'parte0-ambiente.json')


def prepare():
    targets=CATALOG['sites']
    dump(dict(arquivo=INPUT.name, sha256=sha256(INPUT.read_bytes()).hexdigest(),
              total_locais=len(targets), total_registros=sum(len(s['source_records']) for s in targets),
              foco=SITE, correção='Usado único id FAL que já consta no JSON. Nenhum ponto FAL adicional.',
              epoch_utc=utc(START), fim_exclusivo_utc=utc(START+DAYS*DAY), dias=DAYS,
              unidades='km, s, graus e altitude da estação em metros',
              site_datum='WGS84; altitude informada usada como altura elipsoidal na ausência de geóide do cadastro.',
              orbitas='SGP4 com elementos médios sintéticos circulares WGS72, e=0, bstar=0 inicialmente. Altitude é a diferença entre semieixo de entrada e raio equatorial WGS72; altitude osculadora varia.',
              walker='RAAN = raio_inicial + abertura*j/P; M = M0 + 360*k/(N/P) + 360*F*j/N, em graus.',
              contato='Raízes nas amostras de elevação a 10 s com spline e tolerância 0,08 s; extremos de distância e Doppler amostrados a 1 s sobre interpolantes. Bordas incluídas no maior hiato.'),
         ROOT/'scenarios'/'manifesto-entrada.json')
    csv(pd.DataFrame([{k:s.get(k) for k in ('id','name','latitude','longitude','elevation_m','is_study_focus',
                                            'country','state','planned_terminal_count')} for s in targets]),
        ROOT/'scenarios'/'cadastro.csv')
    comparison=[]
    for step in (10,5,2):
        grid=TimeGrid(START,1,step)
        ground=grid.ground([grid.satellite(400,20,0,0)], COORDS)
        contacts=grid.contacts(ground,(5,))[5]
        for count,row in enumerate(contacts,1):
            comparison.append(dict(passo_s=step,passagem=count,**dict(zip(COLS,row))))
        if step==10:
            a,b,*_=contacts[0]
            t=grid.times
            ix=(t>=a+10)&(t<b-10)
            range_speed=np.gradient(ground[0],t)
            data=dict(aos=utc(START+a),los=utc(START+b),duracao_s=b-a,distancia_min_km=contacts[0][3],
                      erro_vel_radial_max_km_s=np.max(np.abs(range_speed[ix]-ground[1][ix])),
                      nota='Doppler = -f*v_radial/c; v_radial é positivo ao afastar.')
            dump(data,OUTPUT/'parte1-exemplo.json')
    csv(pd.DataFrame(comparison),OUTPUT/'parte1-convergencia.csv')


def sid(alt,inc,n,p,mask):
    return f'H{alt}-I{inc:g}-N{n}-P{p}-E{mask}'


def calculate(task):
    alt,inc,extra=task
    group=f'H{alt}-I{inc:g}'
    folder=OUTPUT/('arquiteturas' if extra else 'grade')
    names=[folder/(group+s) for s in ('-resumo.csv','-passagens.csv.gz','-contatos.csv.gz')]
    if all(name.exists() for name in names):
        return group,'retomado'
    grid=TimeGrid(START,DAYS)
    cache={}
    metrics, details, episodes=[],[],[]
    for n,p in ([item for item in ALL if item not in CORE] if extra else CORE):
        satellites=[]
        for plane,slot in product(range(p),range(n//p)):
            raan=round(360*plane/p,9)
            mean=round(360*slot/(n//p),9)
            key=raan,mean
            if key not in cache:
                satellite=grid.satellite(alt,inc,raan,mean)
                cache[key]=grid.contacts(grid.ground([satellite],COORDS))
            satellites.append(cache[key])
        for mask in MASKS:
            name=sid(alt,inc,n,p,mask)
            per_sat=[(i,row) for i,satellite in enumerate(satellites) for row in satellite[mask]]
            windows=union(row for _,row in per_sat)
            metrics.append(dict(cenario=name,local='FAL',alt_km=alt,inclinacao=inc,satelites=n,planos=p,
                                mascara=mask,passagens_individuais=len(per_sat),
                                fracao_taxa_ge275=(sum(row[7] for _,row in per_sat)/sum(row[1]-row[0] for _,row in per_sat)
                                                 if per_sat else 0),**stats(windows)))
            for i,row in per_sat:
                details.append(dict(cenario=name,local='FAL',satelite=i+1,**dict(zip(COLS,row)),
                                    aos_utc=utc(START+row[0]),los_utc=utc(START+row[1]),
                                    duracao_s=row[1]-row[0],doppler_abs_max_868_hz=row[4]*868.1e6/C,
                                    taxa_abs_max_868_hz_s=row[5]*868.1e6/C))
            for a,b in windows:
                episodes.append(dict(cenario=name,aos_s=a,los_s=b))
    for data,path in zip([metrics,details,episodes],names):
        csv(pd.DataFrame(data),path)
    return group,'concluído'


def finalize(extra):
    folder=OUTPUT/('arquiteturas' if extra else 'grade')
    shortlist=pd.concat([pd.read_csv(path) for path in sorted(folder.glob('*resumo.csv'))],ignore_index=True)
    assert len(shortlist)==(480 if extra else 384)
    if extra:
        shortlist=pd.concat([pd.read_csv(OUTPUT/'parte2-grade.csv'),shortlist],ignore_index=True)
    shortlist['estado']='concluído'
    shortlist['motivo']=np.where(shortlist.contatos==0,'sem contato na máscara','')
    groups=shortlist.apply(lambda r:f"H{r.alt_km:g}-I{r.inclinacao:g}",axis=1)
    core=shortlist[['satelites','planos']].apply(tuple,axis=1).isin(CORE)
    shortlist['arquivo_passagens']=['results/'+('grade' if b else 'arquiteturas')+'/'+g+'-passagens.csv.gz'
                                     for b,g in zip(core,groups)]
    shortlist['log_execucao']=['results/parte2-execucao.log' if b else 'results/parte3-execucao.log' for b in core]
    for hits, hours in product((2,4,6,8),(4,6,12,24)):
        shortlist[f'meta_{hits}dia_{hours}h']=(shortlist.contatos_dia>=hits)&(shortlist.maior_hiato_h<=hours)
    csv(shortlist,OUTPUT/('parte3-arquiteturas.csv' if extra else 'parte2-grade.csv'))


def main():
    mode=sys.argv[1]
    if mode=='referencia':
        historical()
        prepare()
        return
    extra=mode=='arquiteturas'
    folder=OUTPUT/('arquiteturas' if extra else 'grade')
    folder.mkdir(exist_ok=True)
    with ProcessPoolExecutor(max_workers=int(os.getenv('NEWSIM_JOBS','6'))) as pool:
        for results in pool.map(calculate,product(ALT,INC,(extra,))):
            print(*results,flush=True)
    finalize(extra)


if __name__=='__main__':
    main()
