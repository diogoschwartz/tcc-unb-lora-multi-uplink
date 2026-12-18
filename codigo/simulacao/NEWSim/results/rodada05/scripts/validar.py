"""Referências e validações obrigatórias da Rodada 05."""
from itertools import product
import numpy as np
import pandas as pd

from radio import *

def main():
    bancada=pd.read_csv(PACK/'dados_bancada/channel_passes_summary.csv')
    reference=pd.read_json(OUT.parent/'parte0-referencia.json')
    x=reference.calculado
    assert len(bancada)==44 and int(x['passagens'])==44
    assert abs(float(x['duracao_mediana_s'])-443)<1 and abs(float(x['taxa_max_hz_s'])-334)<1
    assert abs(bancada.max_abs_doppler_hz.max()-20700)<200
    assert RATE.channel_N_rx.iloc[:4].sum()==491 and RATE.channel_N_tx.iloc[:4].sum()==523
    assert RATE.channel_N_rx.iloc[4:].sum()==3 and RATE.channel_N_tx.iloc[4:].sum()==22
    assert (HIL.recebidos.sum(),HIL.tentativas.sum())==(306,338)
    mode=BY['AU915_SF12_BW125']
    assert abs(toa(mode,51)-2.465792)<1e-6
    assert abs(toa(mode,64)-2.793472)<1e-6
    assert abs(rate_limit(mode,Policy())-93.132257)<1e-5
    fspl=loss(slant(550,np.array([90,45,30,20,10])),915.)
    assert np.max(np.abs(fspl-np.array([146.5,149.2,151.6,153.9,156.9])))<.35
    p=Policy(pol='linear',power=19.1)
    masks=[static_mask(mode,replace(p,cut=side),550)[0] for side in ('positivo','negativo')]
    assert min(masks)>18 and max(masks)<21
    rows=[]
    for f in (401.5,868.1,915.):
        m=replace(mode,f=f)
        true=0.1*f*1e6/C
        rows.append(dict(freq_mhz=f,acel_km_s2=.1,taxa_real_hz_s=true,
                         limite_semtech_hz_s=rate_limit(m,Policy()) if not m.fhss else None,
                        limite_lr_fhss_hz_s=300 if m.fhss else None,
                         transicao_HIL_hz_s=rate_limit(m,Policy(model='medido')),
                         entrega_boa_snr=probability(m,Policy(model='medido'),
                                                    np.array([13.4]),np.array([true]))[0]))
    assert rows[0]['taxa_real_hz_s']<275<rows[-1]['taxa_real_hz_s']
    prob=probability(mode,Policy(model='medido'),np.full(5,13.4),
                     np.array([0.,274.999,275.,299.999,300.]))
    assert np.allclose(prob,[112/117,112/117,1/9,1/9,0])
    write([dict(elevacao_deg=e,fspl_dB=value,referencia_dB=ref)
           for e,value,ref in zip((90,45,30,20,10),fspl,(146.5,149.2,151.6,153.9,156.9))],
          'rodada05-validacao-fspl.csv')
    write(rows,'rodada05-validacao-doppler.csv')
    write([dict(phy_B=a,app_B=b,airtime_s=toa(mode,a)) for a,b in ((51,38),(63,50),(64,51))],
          'rodada05-validacao-airtime.csv')
    mod=[]
    for m in MODES:
        mod.append(dict(perfil=m.key,freq_mhz=m.f,sf=m.sf or None,bw_hz=m.bw,dr=m.dr,
                        sens_dbm=m.sens,sens_sx1302_doc_dbm=m.alt_sens,
                        max_sem_dwell_B=m.max0,max_com_dwell_B=m.max1,toa_63_phy_s=toa(m,63),
                        toa_64_phy_s=toa(m,64),toa_50_phy_s=toa(m,50),
                        cabe_50_no_dwell=compliant(m,Policy(dwell=True)) if m.f==915 else None,
                        limite_semtech_hz_s=rate_limit(m,Policy()) if not m.fhss else None,
                        limite_lr_fhss_hz_s=300 if m.fhss else None,
                        transicao_HIL_hz_s=275 if m.sf==12 and m.bw==125000 else None,
                        limitador_estatico_hz=min(m.bw/4,38300) if m.fhss else m.bw/4,
                        calibracao=dap(m),origem=m.hypothesis))
    write(mod,'rodada05-modulacoes.csv')
    lines=f'AlfaCrux {int(x["passagens"])} passagens, mediana {x["duracao_mediana_s"]:.3f}s, pico {x["taxa_max_hz_s"]:.3f}Hz/s; máscaras {masks}'
    print(lines,flush=True)

if __name__=='__main__':
    main()
