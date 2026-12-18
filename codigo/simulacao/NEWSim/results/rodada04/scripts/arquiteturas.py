"""Grade realista de arquiteturas, cobertura e seleção dos casos de rede."""
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
import os

import numpy as np
import pandas as pd

from modelo import (P0,P1,P2,P3,P4,BASE,CATALOG,DAY,DAYS,END,OUT,architectures,clock,
                    evaluate,ground,episodes,reduce,mask,write)

BRAZIL=[s for s in CATALOG['sites'] if s['country']=='Brazil']
T2_SUMMARY=30*24
D2=16*48
D3=32*48


def availability(orbit,profile,site,step=30):
    if site['id']=='FAL':
        coord=(site['latitude'],site['longitude'],site['elevation_m'])
    else:
        coord=(site['latitude'],site['longitude'],site.get('elevation_m') or 0)
    g=clock(step)
    on=np.zeros(len(g.times),dtype=bool)
    for key in orbit.sats:
        d,v,e,a=ground(step,key,coord)
        ix=e>=5
        on[ix]|=evaluate(profile,d[ix],v[ix],e[ix],a[ix])[0]
    left,right=episodes(on,g.times,60)
    a,b=g.times[left],g.times[right]
    gaps=np.r_[a[0],a[1:]-b[:-1],END-b[-1]] if len(a) else [END]
    return len(left)/DAYS,max(gaps)/3600


def job(orbit):
    rows=[]
    for profile in BASE:
        row=reduce(orbit,profile)
        metrics=[availability(orbit,profile,s) for s in BRAZIL]
        row['br_cobertos']=sum(x>0 for x,_ in metrics)
        row['br_fora']='|'.join(s['name'] for s,(x,_) in zip(BRAZIL,metrics) if x==0)
        row.update({f'br_ate_{h}h':sum(g<=h and x>0 for x,g in metrics) for h in (2,4,6,12)})
        row['mascara_550_referencia_deg']=mask(profile,550)[0]
        row['estado']='concluído'
        rows.append(row)
    return rows


def select(table):
    models={o.name:o for o in architectures()}
    def pick(df):
        return df.sort_values(['util_maior_hiato_h','br_ate_6h','bytes_continuo_dia'],
                              ascending=[True,False,False]).iloc[0].arquitetura
    grow=pick(table.query("classe=='SSO distribuída' and satelites==3 and link=='P1' and util_contatos>0"))
    low=pick(table.query("classe!='teto regional' and satelites<=3 and link=='P4' and util_contatos>0"))
    return [('demonstrador',models['SSO550_N1P1'],P1),('crescimento',models[grow],P1),
            ('licenciada_401',models[low],P4),('teto',models['REG12'],P1)]


def demand(row,option):
    a=row['bytes_um_quadro_dia']
    b=row['bytes_continuo_dia']
    t0=50*row['util_contatos_dia']
    levels={'T0':t0,'T1_D2':t0+D2,'T1_D3':t0+D3,'T2':t0+T2_SUMMARY,'T3':696000,'T4':7020000}
    return [dict(opcao=option,arquitetura=row['arquitetura'],perfil=row['perfil'],nivel=k,
                 demanda_B_dia=val,capacidade_um_quadro_B_dia=a,capacidade_continua_B_dia=b,
                 margem_continua_B_dia=b-val,
                 capacidade_dwell400_ativa_B_dia=(b if row['link']=='P3' or row['toa_50B_s']<=.4 else 0)
                 if row['link'] in ('P1','P2','P3') else None,
                 razao_demanda_capacidade=val/b if b else None,
                 bytes_hora_adicionais=max(0,b-t0)/24,atende_continuo=bool(b and b>=val),
                 simulado_em_fila=k in ('T0','T1_D2'),
                 origem='T0 50 B/janela, D2 16 B×48, D3 32 B×48, T2 30 B×24; T3/T4 divisão analítica')
            for k,val in levels.items()]


def main():
    jobs=int(os.getenv('R04_JOBS','8'))
    rows=[]
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        for orbit,b in zip(architectures(),pool.map(job,architectures())):
            rows.extend(b)
            print(orbit.name,'concluída',flush=True)
    table=pd.DataFrame(rows)
    write(rows,'rodada04-arquiteturas.csv')
    choices=select(table)
    final=[]
    loc=[]
    for tag,orbit,base in choices:
        for profile in (P0,P1,P2,P3,P4,replace(P1,ant='vertical'),replace(P4,ant='vertical'),
                        replace(base,model='semtech')):
            row=reduce(orbit,profile)
            row['opcao']=tag
            row['mascara_550_referencia_deg']=mask(profile,550)[0]
            final.append(row)
        for site in CATALOG['sites']:
            contacts,gap=availability(orbit,base,site)
            loc.append(dict(opcao=tag,arquitetura=orbit.name,perfil=base.key,
                            local=site['id'],nome=site['name'],pais=site['country'],
                            latitude=site['latitude'],longitude=site['longitude'],
                            uteis_dia=contacts,maior_hiato_util_h=gap,origem='Cadastro NEWSim e geometria a 30 s'))
    write(final,'rodada04-finalistas-enlaces.csv')
    write(loc,'rodada04-finalistas-locais.csv')
    write([r for row in rows for r in demand(row,'grade')]+
          [r for row in final for r in demand(row,row['opcao'])],'rodada04-dados.csv')


if __name__=='__main__':
    main()
