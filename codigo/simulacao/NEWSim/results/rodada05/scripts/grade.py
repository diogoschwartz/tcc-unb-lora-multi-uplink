"""Varredura de enlace, arquitetura, capacidade e passagens históricas."""
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from dataclasses import asdict
from functools import lru_cache
from datetime import datetime, timezone
import json
import os

from sgp4.api import Satrec, WGS72
from radio import *
from modelo import TimeGrid

BRAZIL=[s for s in CATALOG['sites'] if s['country']=='Brazil']
GROUPS=(
    ('adapt_915_125',tuple(m for m in MODES if m.f==915 and m.bw==125000)),
    ('adapt_915_500',tuple(m for m in MODES if m.f==915 and m.bw==500000)),
    ('adapt_401_125',tuple(m for m in MODES if m.f==401.5 and m.bw==125000)),
    ('adapt_401_250',tuple(m for m in MODES if m.f==401.5 and m.bw==250000)),
)
POWER=(14,19.1,22,30)
ALT=(460,500,550,600)
NWORK=int(os.environ.get('RODADA05_WORKERS','6'))

def site_coords(site):
    if site['id']=='FAL':
        return COORDS
    from estacoes import coords
    return coords(site)

def pack(args,step):
    args=np.asarray(args)
    ticks=np.flatnonzero((args[:,2,:-1]>=5).any(axis=0))
    return ticks,args[:,:,ticks],step

def link_state(mode,policy,packed):
    ticks,args,step=packed
    d,v,e,a=args.transpose(1,0,2)
    use,p,margin_,rate,cfo=evaluations(mode,policy,d,v,e,a)
    return use,p,margin_,rate,cfo

def runs(ticks,step,minimum=60):
    groups=np.split(ticks,np.flatnonzero(np.diff(ticks)>1)+1)
    return np.array([(g[0]*step,(g[-1]+1)*step) for g in groups if len(g)*step>=minimum]).reshape(-1,2)

def collapse(packed,p):
    ticks,args,_=packed
    idx=np.argmax(p,axis=0)
    col=np.arange(len(ticks))
    return p[idx,col],idx

def reduce_p(packed,p,air,days=DAYS,k=1,airtime_by_tick=None):
    ticks,_,step=packed
    w=runs(ticks[p>0],step)
    duration=w[:,1]-w[:,0]
    mid=np.searchsorted(ticks,(w[:,0]+((duration/step-1)//2)*step)/step).astype(int)
    probability=p[mid]
    n_frame=[]
    independent=1-(1-p)**k
    used_probability=[]
    for a,b in w:
        x,y=np.searchsorted(ticks,np.array([a,b])/step)
        local=independent[x:y]
        time_air=air if airtime_by_tick is None else airtime_by_tick[x:y]
        n=np.floor(np.sum(np.broadcast_to(step/(time_air*k),local.shape))+1e-12)
        n_frame.append(n*local.mean())
        used_probability.append(local.mean())
    windows_possible=(duration>=air*k) if airtime_by_tick is None else (duration>=airtime_by_tick[mid]*k)
    one=np.sum((1-(1-probability)**k)*windows_possible)*50
    full=sum(n_frame)*50
    values=stats(w,days)
    return dict(**values,min_uteis_dia=duration.sum()/60/days,
                pdr_quadro_medio=float(probability.mean()) if len(mid) else np.nan,
                pdr_oportunidade_com_repeticao=np.mean(1-(1-probability)**k) if len(mid) else np.nan,
                pdr_oportunidade_repeticao_correlacao_total=np.mean(probability) if len(mid) else np.nan,
                tentativa_independente_modelada=k>1,repeticoes=k,bytes_um_quadro_dia=one/days,
                bytes_continuo_dia=full/days,bytes_continuo_passagem=full/len(w) if len(w) else 0,
                bytes_um_quadro_passagem=one/len(w) if len(w) else 0)

def episode_index(packed):
    ticks,args,step=packed
    return {e:runs(ticks[(args[:,2,:]>=e).any(axis=0)],step,0) for e in (5,10,15)}

def summarize(mode,policy,packed,geo,days=DAYS):
    use,p,m,rate,cfo=link_state(mode,policy,packed)
    _,args,_=packed
    above=args[:,2,:]>=policy.floor
    denom=int(above.sum())
    probability,_=collapse(packed,p)
    tx_eirp=policy.power+float(np.max(gain(np.linspace(0,90,901),policy.ant,policy.cut)))
    hard=rate_limit(mode,policy)
    return (dict(modulacao=mode.key,frequencia_MHz=mode.f,sf=mode.sf,bw_Hz=mode.bw,dr=mode.dr,
                 calibracao=dap(mode),
                 **asdict(policy),airtime_63phy_s=toa(mode,63),eirp_pico_dBm=tx_eirp,
                 habilitado_dwell=bool(compliant(mode,replace(policy,dwell=True))),
                 limite_doppler_Hz_s=hard,
                 fracao_contato_acima_limite=((rate>=hard)&above).sum()/denom if denom else np.nan,
                 fracao_contato_bloqueada_cfo=((cfo>(38300 if mode.fhss else mode.bw/4))&above).sum()/denom if denom else np.nan,
                 margem_max_dB=float(np.max(m[above])) if denom else np.nan,
                 **{f'geo_{k}':x for k,x in stats(geo[policy.floor],days).items()},
                 **reduce_p(packed,probability,toa(mode,63),days)),
            p)

def grade_alt(h):
    step=10
    packed=pack([ground(step,(h,physical_sso(h),0,0),COORDS)],step)
    geo=episode_index(packed)
    rows=[]
    for mode in MODES:
        base=nominal(mode)
        models=('medido','semtech') if base.model=='medido' else (base.model,)
        configs=[]
        for policy,power,ant,pol in product(models,POWER,(('patch','positivo'),('patch','negativo'),
                                               ('patch','pior'),('vertical','pior')),('RHCP','linear')):
            configs.append(('grade',replace(base,power=power,ant=ant[0],cut=ant[1],pol=pol,model=policy)))
        for ant,pol in product(('patch','vertical'),('RHCP','linear')):
            p=replace(base,ant=ant,pol=pol)
            configs.extend((f'mascara_{floor}',replace(p,floor=floor)) for floor in (5,15))
        configs+= [(f'ganho_rx_{g}',replace(base,gain=g)) for g in (3,6)]
        configs+= [(f'oscilador_{ppm}',replace(base,ppm=ppm)) for ppm in (5,10)]
        if base.model=='medido':
            configs+= [('snr_alternativo',replace(base,snr=-20))]
            configs+= [(q,replace(base,mapping=q)) for q in ('mínimo','produto','frechet_inferior')]
        if mode.fhss:
            configs+= [('pdr_terrestre_99',replace(base,fhss_p=.99))]
        if mode.alt_sens is not None:
            configs+= [('referencia_SX1302',replace(base,sensitivity=mode.alt_sens))]
        for strategy,p in configs:
            row,_=summarize(mode,p,packed,geo)
            mn,mx=static_mask(mode,p,h)
            rows.append(dict(alt_km=h,cenario=strategy,mascara_util_min_deg=mn,mascara_util_max_deg=mx,**row))
    return rows

def arch_info(orbit):
    return dict(arquitetura=orbit.name,classe=orbit.group,satelites=len(orbit.sats),planos=orbit.planes,
                alt_km=orbit.sats[0][0],inclinacao_deg=orbit.sats[0][1],
                separacao_RAAN_deg=orbit.separation,
                elementos='|'.join('/'.join(f'{x:.7g}' for x in sat) for sat in orbit.sats))

def standard_policies(mode):
    p=nominal(mode)
    yield 'nominal',p
    if mode.sf==12 and mode.bw==125000:
        yield 'taxa_semtech',replace(p,model='semtech')
    if mode.f==915 and mode.bw==500000:
        yield 'LS300_19dBm',replace(p,power=19.1)
    if mode.f==915 and mode.sf==12 and mode.bw==125000:
        yield 'R04_P1_corrigido',replace(p,power=19.1,pol='linear')

def synthetic(orbit,coords,step=10):
    return pack([ground(step,key,coords) for key in orbit.sats],step)

def adaptive(packed,modes,values):
    n=len(packed[0])
    res=np.zeros(n)
    air=np.full(n,toa(modes[-1],63))
    sfs=np.zeros(n,int)
    for m in modes:
        p,_=collapse(packed,values[m.key])
        change=(res==0)&(p>0)
        res[change]=p[change]
        air[change]=toa(m,63)
        sfs[change]=m.sf
    return res,air,sfs

def arch_job(orbit):
    packed=synthetic(orbit,COORDS)
    geo=episode_index(packed)
    rows=[]
    values={}
    for mode in MODES:
        for case,p in standard_policies(mode):
            row,pr=summarize(mode,p,packed,geo)
            if case=='nominal':
                values[mode.key]=pr
            rows.append(dict(**arch_info(orbit),cenario=case,estrategia='fixo',**row))
    for label,modes in GROUPS:
        res,air,sfs=adaptive(packed,modes,values)
        for k in (1,2,3):
            rows.append(dict(**arch_info(orbit),cenario='nominal',estrategia='adaptativo',modulacao=label,
                             frequencia_MHz=modes[0].f,bw_Hz=modes[0].bw,
                             calibracao='HIL apenas SF12/125; demais SF são teto',
                             selecao_sf='|'.join(f'{i}:{np.count_nonzero(sfs==i)}' for i in sorted(set(sfs)-{0})),
                             **reduce_p(packed,res,1.,k=k,airtime_by_tick=air)))
    return rows

def historical():
    registry=json.loads((OUT/'dados/consulta-comercial.json').read_text())
    expected={46492:'LACUNASAT-3',47948:'LACUNASAT-2B',56214:'LS3C'}
    models={}
    status={}
    for n,name in expected.items():
        item=registry[str(n)]
        cat=item.get('catalogo') or {}
        ok=(cat.get('OBJECT_NAME')==name or item.get('nomes_GP')==[name]) and item.get('tles',0)>0
        status[n]=f'{item.get("tles",0)} registros GP' if ok else 'identificação ou GP pendente'
        if ok:
            path=OUT/'dados'/f'gp-{n}.json'
            tl=json.loads(path.read_text())
            models[n]=[Satrec.twoline2rv(x['TLE_LINE1'],x['TLE_LINE2'],WGS72) for x in tl]
    cfg=[(n,[m]) for n,m in models.items()]
    if len(models)==len(expected):
        cfg.append(('frota',list(models.values())))
    start=datetime(2023,6,1,tzinfo=timezone.utc).timestamp()
    grid=TimeGrid(start,15,10)
    cases=[]
    rows=[]
    for label,modelset in cfg:
        inputs=[]
        for m in modelset:
            d,v,e=grid.ground(m,COORDS)

            a=np.gradient(v,10,edge_order=2)
            epochs=np.array([model.jdsatepoch+model.jdsatepochF for model in m])
            jd,part,*_=grid.frames
            cuts=np.searchsorted(jd+part,(epochs[:-1]+epochs[1:])/2)
            for x in cuts:
                if 1<x<len(v)-1:
                    a[x-1]=(v[x-1]-v[x-2])/10
                    a[x]=(v[x+1]-v[x])/10
            inputs.append((d,v,e,a))
        packed=pack(inputs,10)
        geo=episode_index(packed)
        for mode in MODES:
            if mode.f==868.1:
                continue
            p=replace(nominal(mode),power=19.1)
            row,ps=summarize(mode,p,packed,geo,15)
            main=mode.f==915 and mode.bw==500000
            rows.append(dict(frota=label,candidata_principal_500kHz=main,dias=15,satelites=len(modelset),**row))
            if main:
                for a,b in runs(packed[0][ps.max(axis=0)>0],10):
                    cases.append(dict(frota=label,modulacao=mode.key,
                                      inicio_utc=datetime.fromtimestamp(start+a,timezone.utc).isoformat(),
                                      fim_utc=datetime.fromtimestamp(start+b,timezone.utc).isoformat(),
                                      duracao_s=b-a))
    write(rows or [dict(frota='pendente')],'rodada05-comercial.csv')
    write(cases or [dict(frota='pendente')],'rodada05-comercial-janelas.csv')
    descriptions='\n'.join(f'- {n} — {name}, {status[n]}' for n,name in expected.items())
    (OUT/'rodada05-comercial.md').write_text(f'''# Passagens geométricas e de enlace da frota em órbita

Janela de 1 a 15 de junho de 2023 UTC, incluídos. FAL, amostragem de 10 s e TLE do GP History mais próximo de cada instante. As perdas e antenas são hipóteses da seção 3. Valores por satélite e frota conjunta estão no CSV. LoRa a 500 kHz e 19,1 dBm com patch RHCP LS300 é a família principal. O SF do equipamento comercial fica em aberto. Os CSVs separam as variantes SF8–SF12.

{descriptions}

LS2f é catalogado como LS3C e tem operação confirmada desde 17/04/2023. Para LacunaSat-3 e LacunaSat-2B, a evidência de 2023 confirma presença em órbita. A métrica de enlace não permite inferir serviço ativo, disponibilidade comercial, latência contratual ou carga do operador. A [LacunaSat 4A](https://www.nanosats.eu/sat/lemur-2-lacuna), catalogada como [LEMUR-2-KARENDARRELL, NORAD 64841](https://celestrak.org/Norad/elements/table.php?FORMAT=json&GROUP=spire), foi lançada em 2025 e está fora da janela histórica. Nenhum satélite da LizzieSat foi incluído.

Fontes: [Space-Track GP History](https://www.space-track.org/), [CelesTrak SATCAT](https://celestrak.org/satcat/search.php), [operador LS2f](https://lacuna-space.com/lacuna-space-launches-latest-ls2f-satellite-with-nanoavionics-space-x/), [LS2f/LS3C](https://www.nanosats.eu/sat/ls2f).
''')

def data_table(rows):
    wanted=[]
    for section,rr in rows:
        for r in rr:
            if section=='FAL monossatélite' and (r['cenario']!='grade' or r['power']!=nominal(BY[r['modulacao']]).power or
               r['ant']!='patch' or r['cut']!='pior' or r['pol']!='RHCP' or r['model']!=nominal(BY[r['modulacao']]).model):
                continue
            if section=='FAL arquiteturas' and r['cenario']!='nominal':
                continue
            one=r['bytes_um_quadro_dia']
            cap=r['bytes_continuo_dia']
            t0=r['contatos_dia']*50
            excedente=max(0,cap-t0)

            attainable='T2 + T1 D3' if t0 and excedente>=D3+720 else ('T1 D3' if t0 and excedente>=D3 else
                         'T1 D2' if t0 and excedente>=D2 else ('T2' if t0 and excedente>=720 else ('T0' if t0 else 'nenhum')))
            wanted.append(dict(campanha=section,**{k:r.get(k) for k in ('arquitetura','alt_km','modulacao',
                               'estrategia','repeticoes','calibracao','contatos_dia','airtime_63phy_s',
                               'dr','habilitado_dwell','bytes_um_quadro_passagem','bytes_continuo_passagem')},
                               T0_gerado_B_dia=t0,T0_entrega_esperada_B_dia=one,
                               capacidade_continua_B_dia=cap,T1_D2_incremento_B_dia=D2,
                               T1_D3_incremento_B_dia=D3,T2_incremento_B_dia=720,
                               resumo_extra_B_h=excedente/24,nivel_capacidade_continua=attainable,
                               T3_demanda_B_dia=696000,T4_demanda_B_dia=7020000,bruto_demanda_B_dia=207800000,
                               FAL_registros_B_dia=13100,FAL_transferidos_B_dia=83700,
                               modo_alto_volume='somente analítico'))
    write(wanted,'rodada05-dados.csv')

def main():
    historical()
    print('Comercial calculado',flush=True)
    state.cache_clear()
    with ProcessPoolExecutor(NWORK) as exe:
        first=[r for group in exe.map(grade_alt,ALT) for r in group]
        write(first,'rodada05-enlace.csv')
        print(f'Grade de enlace: {len(first)} linhas',flush=True)
        data_table([('FAL monossatélite',first)])
        ars=list(architectures())
        second=[]
        for n,res in enumerate(exe.map(arch_job,ars,chunksize=2),1):
            second.extend(res)
            if n%10==0 or n==len(ars):
                print(f'Arquiteturas FAL: {n}/{len(ars)}',flush=True)
        write(second,'rodada05-arquiteturas.csv')
    data_table([('FAL monossatélite',first),('FAL arquiteturas',second)])

if __name__=='__main__':
    main()
