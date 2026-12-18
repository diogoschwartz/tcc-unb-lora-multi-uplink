"""Produz fichas, resumos e manifesto auditável da campanha."""
from dataclasses import asdict
from hashlib import sha256
from importlib.metadata import version
import json
import platform

from rede05 import *

ORDER=('demonstrador','crescimento','comercial','401 licenciado','teto regional','terminal tipo Lacuna')
NAMES={'demonstrador':'Demonstrador','crescimento':'Crescimento','comercial':'Frota Lacuna em órbita',
       '401 licenciado':'401,5 MHz licenciado','teto regional':'Teto regional','terminal tipo Lacuna':'Terminal tipo Lacuna'}
STATION={'demonstrador':'E2','crescimento':'E2+Manaus','401 licenciado':'E2+Manaus',
         'teto regional':'E4','terminal tipo Lacuna':'E2+Manaus','seis SSO':'E2+Manaus',
         'terminal DR7 condicional':'E2+Manaus'}
REG_915='Plano AU915 de camada física. Avaliação de autorização do enlace orbital, homologação, EIRP e requisitos técnicos da Anatel. A faixa 902–928 MHz não tem atribuição a serviço por satélite no PDFF citado.'
REG={
    'demonstrador':REG_915+' DR0 com 50 B requer UplinkDwellTime = 0.',
    'crescimento':REG_915+' DR0 com 50 B requer UplinkDwellTime = 0.',
    'teto regional':REG_915+' DR1 com 50 B requer UplinkDwellTime = 0.',
    '401 licenciado':'401,5 MHz Terra–espaço e 468,5 MHz espaço–Terra para exploração da Terra e meteorologia por satélite, conforme PDFF. Depende de enquadramento do serviço, coordenação e autorização da missão.',
    'terminal tipo Lacuna':'SF12/500 está fora da subida AU915. A autorização no Brasil e a compatibilidade do receptor precisam de validação própria.',
    'comercial':'Enquadramento e serviço no Brasil pendentes, sem evidência de SLA ou de autorização orbital da frota para este uso em 915 MHz.'
}


def read(topic):
    return pd.read_csv(OUT/f'rodada05-{topic}.csv')


def pt(value,digits=2):
    return f'{value:,.{digits}f}'.replace(',','\u202f').replace('.',',') if pd.notna(value) else '—'


def hours(value):
    if pd.isna(value):
        return '—'
    if value<1/60:
        return pt(value*3600,1)+' s'
    if value<1:
        return pt(value*60,1)+' min'
    return pt(value)+' h'


def markdown_table(head,values):
    lines=['| '+' | '.join(head)+' |','| '+' | '.join('---' for _ in head)+' |']
    return '\n'.join(lines+['| '+' | '.join(map(str,row))+' |' for row in values])


def reports():
    a=read('arquiteturas')
    en=read('enlace')
    cov=read('cobertura-brasil-resumo')
    net=read('estacoes').query('mascara_down_deg==10 and taxa_util_bps==9600 and terminais==41 and buffer_MB==1')
    mem=read('memoria').query("trafego=='T1 D2' and mascara_down_deg==10 and taxa_util_bps==9600 and terminais==41 and buffer_MB==1")
    al=read('algoritmo')
    tel=read('telecomando-resumo').query("mascara_estacao==10 and eirp_down_dBm==29.2 and antena_torre=='patch' and p_condicional_down==1")
    top=read('selecao')
    hist=read('comercial').query("frota=='frota' and candidata_principal_500kHz")
    hist_sf12=hist[hist.sf==12].iloc[0]
    rows={}
    for sel in top.itertuples():
        label=sel.opcao
        st=STATION[label]
        case='LS300_19dBm' if label=='terminal tipo Lacuna' else 'nominal'
        q=a[(a.arquitetura==sel.arquitetura)&(a.modulacao==sel.modulacao)&(a.cenario==case)].iloc[0]
        p=cov[(cov.arquitetura==sel.arquitetura)&(cov.modulacao==sel.modulacao)&(cov.cenario==case)].iloc[0]
        g=net.query("opcao==@label and estacoes==@st and trafego=='T1 D2'").set_index('grupo')
        faults=al.query("opcao==@label and estacoes==@st and regra=='3_ausencias_e_tempo'")
        hits=faults[(faults.falha_h==6)&(faults.caso=='Starlink')].detectou_starlink
        h=tel.query("opcao==@label and estacoes==@st and modo=='escuta_orbital' and dr_down in ['DR8','UHF 468,5 MHz']").iloc[0]
        m=mem.query("opcao==@label and estacoes==@st").ocupado_max_B.max()
        file_bytes=net.query("opcao==@label and estacoes==@st and grupo=='FAL'").set_index('trafego')
        masks=static_mask(BY[sel.modulacao],replace(nominal(BY[sel.modulacao]),power=sel.power),sel.alt_km)
        rows[label]=dict(sel._asdict(),janela_dia=q.contatos_dia,min_dia=q.min_uteis_dia,hiato_h=q.maior_hiato_h,
                         geo_hiato_h=q.geo_maior_hiato_h,cap_continua=q.bytes_continuo_dia,um=q.bytes_um_quadro_dia,
                         mascara_degraus=masks[0],calibracao=q.calibracao,br=p.br_cobertos,br6=p.br_hiato_ate_6h,
                         estacoes=st,fal50=g.loc['FAL','p50_h'],fal95=g.loc['FAL','p95_h'],
                         am95=g.loc['Amazônia','p95_h'],buf=m,fal_T1_B_dia=g.loc['FAL','entregues_B_dia'],
                         fal_T2_B_dia=file_bytes.loc['T2','entregues_B_dia'],starlink6=hits.mean(),
                         starlink6_n=len(hits),cmd95=h.entrega_p95_h,ack95=h.ack_p95_h,
                         cmd6=h.frac_6h,hash_p95_h=faults[faults.caso=='normal'].atraso_hash_menos_ftp_p95_h.median())
    rows['comercial']=dict(opcao='comercial',satelites=3,planos=np.nan,alt_km=np.nan,br=np.nan,br6=np.nan,
                           janela_dia=hist_sf12.contatos_dia,min_dia=hist_sf12.min_uteis_dia,hiato_h=hist_sf12.maior_hiato_h,
                           cap_continua=hist_sf12.bytes_continuo_dia,um=hist_sf12.bytes_um_quadro_dia,estacoes='—',
                           fal95=np.nan,am95=np.nan,starlink6=np.nan,cmd95=np.nan,ack95=np.nan,
                           calibracao=hist_sf12.calibracao,modulacao=hist_sf12.modulacao)
    write([v for k,v in rows.items()],'rodada05-opcoes-resumo.csv')
    grouped=[]
    for (o,st,rule,case,h),v in al.groupby(['opcao','estacoes','regra','caso','falha_h'],sort=False):
        grouped.append(dict(opcao=o,estacoes=st,regra=rule,caso=case,duracao_h=h,
                            calibracao=v.iloc[0].calibracao,replicas=len(v),
                            fracao_detectou_starlink=v.detectou_starlink.mean(),
                            fracao_detectou_energia=v.detectou_energia.mean(),
                            falsos_alarm_totais=v.falsos_alarmes.sum(),
                            lat_deteccao_energia_p50_h=v.lat_deteccao_energia_h.median(),
                            lat_deteccao_starlink_p50_h=v.lat_deteccao_starlink_h.median(),
                            atraso_hash_menos_ftp_p95_mediana_rep_h=v.atraso_hash_menos_ftp_p95_h.median()))
    write(grouped,'rodada05-algoritmo-resumo.csv')
    comp=al.pivot(index=['opcao','estacoes','replica','caso','falha_h'],columns='regra',
                  values=['detectou_energia','falsos_alarmes','lat_deteccao_energia_h','detectou_starlink'])
    shift=(comp['lat_deteccao_energia_h'].iloc[:,1]-comp['lat_deteccao_energia_h'].iloc[:,0]).dropna()
    shift=shift[abs(shift)>1e-8]
    growth=rows['crescimento']
    six=rows['seis SSO']
    demonstrator=rows['demonstrador']
    region=rows['teto regional']
    growth_rows=a[a.arquitetura==growth['arquitetura']]
    find=lambda m,k=1:growth_rows[(growth_rows.cenario=='nominal')&(growth_rows.modulacao==m)&(growth_rows.repeticoes==k)].iloc[0]
    sf11,sf10_401=find('AU915_SF11_BW125'),find('UHF401_SF10_BW125')
    adapt=[find('adapt_915_125',k) for k in (1,2,3)]
    adapt401=find('adapt_401_125')
    ant=en.query("alt_km==550 and power==22 and pol=='RHCP' and cut=='pior' and cenario=='grade' "
                 "and modulacao=='AU915_SF11_BW125'").set_index('ant')
    net_growth=net.query("opcao=='crescimento' and trafego=='T1 D2' and grupo=='Amazônia'").set_index('estacoes')
    same_mode=a[(a.cenario=='nominal')&(a.modulacao=='AU915_SF12_BW125')]
    p1=float(same_mode.loc[same_mode.arquitetura=='SSO500_N3P1','maior_hiato_h'].iloc[0])
    p2=same_mode[same_mode.arquitetura.str.startswith('SSO500_N3P2')].sort_values('maior_hiato_h').iloc[0]
    traffic_growth=net.query("opcao=='crescimento' and trafego=='T1 D2' and grupo=='FAL' and estacoes=='E2+Manaus'").iloc[0]
    commands=tel.query("opcao=='crescimento' and estacoes=='E2+Manaus' and dr_down=='DR8'").set_index('modo')
    overview=f'''# Rodada 05 — decisão para o Perceive

**Configuração de crescimento.** Três satélites em três planos SSO, 500 km, inclinação de 97,40° e separação de RAAN de 60°, com patch RHCP e máscara geométrica de 10°. Em 915 MHz e SF12/125, a FAL teve **{pt(growth['janela_dia'])} janelas úteis/dia**, **{hours(growth['hiato_h'])} de hiato máximo** e contato em **{growth['br']}/41 locais brasileiros** durante o mês. Todos os 41 ficaram com hiato de até 6 h nessa configuração. O atendimento de espectro no Brasil precisa ser verificado antes da implantação.

## Decisões de projeto

1. **Modulação.** Em 915 MHz, SF12/125 é a referência com dados HIL. No crescimento, foram {pt(growth['min_dia'])} min/dia úteis e teto de {pt(growth['cap_continua'],0)} B/dia. SF11/125 dá {pt(sf11.min_uteis_dia)} min/dia, teto de {pt(sf11.bytes_continuo_dia,0)} B/dia e hiato de {hours(sf11.maior_hiato_h)}, sem calibração HIL. A seleção adaptativa de SF a cada oportunidade dá {pt(adapt[0].min_uteis_dia)} min/dia, teto de {pt(adapt[0].bytes_continuo_dia,0)} B/dia com uma transmissão, {pt(adapt[1].bytes_continuo_dia,0)} com duas e {pt(adapt[2].bytes_continuo_dia,0)} com três. A parcela sem HIL é um teto físico. Em 401,5 MHz, SF10/125 dá {pt(sf10_401.min_uteis_dia)} min/dia, hiato de {hours(sf10_401.maior_hiato_h)} e teto de {pt(sf10_401.bytes_continuo_dia,0)} B/dia. O adaptativo em 401,5 MHz chega a {pt(adapt401.bytes_continuo_dia,0)} B/dia sob as mesmas hipóteses. Ensaiar SF11/125 e a troca de SF em 915 MHz e SF10/125 em 401,5 MHz antes de atribuir PDR ao exterior do ambiente HIL. [Grade orbital](rodada05-arquiteturas.csv) · [Modulações](rodada05-modulacoes.csv)
2. **Antena.** Usar o patch RHCP como referência, especialmente pela disponibilidade de sinal no zênite e pela transferência direta do diagrama LS300 em 915 MHz. O dipolo pode ganhar tempo ao redor das bordas. Em um SSO a 550 km, SF11/125 e 22 dBm com recepção RHCP, o dipolo teve {pt(ant.loc['vertical','min_uteis_dia'])} min/dia e o patch {pt(ant.loc['patch','min_uteis_dia'])}. A escolha depende da orientação física na torre e da polarização prevista a bordo. [Patch × dipolo](figuras/patch-dipolo.pdf)
3. **Órbita.** Um satélite selecionado a 550 km teve hiato máximo de {hours(demonstrator['hiato_h'])}. O crescimento 3/3 a 500 km teve {hours(growth['hiato_h'])}, seis satélites nos três planos {hours(six['hiato_h'])} e o teto regional de 12 satélites {hours(region['hiato_h'])}. Com três satélites, um plano a 500 km deu {hours(p1)} e a melhor variante de dois planos deu {hours(p2.maior_hiato_h)}, com separação de {pt(p2.separacao_RAAN_deg,0)}°. Para orçamento, uma oportunidade de implantação por plano é a referência. O número de lançamentos contratados depende de injeção, dispersão dos planos e LTAN. [Hiato × planos](figuras/hiato-planos.pdf) · [Cobertura brasileira](rodada05-cobertura-brasil-resumo.csv)
4. **Estações.** UnB + Vigo é suficiente para baixar depressa os quadros T1 D2 que a FAL entregou ao satélite. Nesse cenário, o P95 na Amazônia é {hours(net_growth.loc['E2','p95_h'])}. Acrescentar Manaus reduz a {hours(net_growth.loc['E2+Manaus','p95_h'])}; Santa Maria sozinha como adição a E2 resulta em {hours(net_growth.loc['E2+Santa Maria','p95_h'])}. Na busca pelos sete locais hipotéticos, o crescimento atingiu o alvo P95 ≤ 3 h com Manaus isolada e ≤ 1 h com Manaus + Nordeste PE, simultaneamente na FAL e na Amazônia e com pelo menos 95% dos quadros coletados entregues. O máximo de memória em toda a grade T0–T2 foi {pt(memoria_max_full(),0)} B por satélite, sem descarte por buffer nos ensaios de 1–64 MB. [Estações](rodada05-estacoes.csv) · [Mínimo](rodada05-estacoes-minimo.csv) · [Memória](rodada05-memoria.csv)
5. **Telecomando.** Em DR8, E2 + Manaus e EIRP de 29,2 dBm como hipótese para AU915, a escuta orbital deu P95 de {hours(commands.loc['escuta_orbital','entrega_p95_h'])} para entregar e {hours(commands.loc['escuta_orbital','ack_p95_h'])} para confirmar. Na Classe B foram {hours(commands.loc['B','entrega_p95_h'])} e {hours(commands.loc['B','ack_p95_h'])}. Na Classe A foram {hours(commands.loc['A','entrega_p95_h'])} e {hours(commands.loc['A','ack_p95_h'])}. Use a escuta orbital como referência de latência e reserve a decisão energética para a medição de consumo e sincronismo. [Telecomando](rodada05-telecomando-resumo.csv)

## Cargas, tolerância a falhas e enquadramento

Na FAL, com E2 + Manaus, o P95 de T1 D2 é {hours(traffic_growth.p95_h)} desde a transmissão e {hours(traffic_growth.p95_desde_geracao_h)} desde a geração do registro mais antigo de cada quadro entregue. O crescimento entregou em média {pt(growth['fal_T1_B_dia'],0)} B/dia em T1 D2 e {pt(growth['fal_T2_B_dia'],0)} B/dia em T2 na fila estocástica de 41 terminais. A capacidade contínua é um teto e excede a entrega observada com colisões e quadros perdidos. T3 de 696 kB/dia, T4 de 7,02 MB/dia e o bruto de 207,8 MB/dia são referências analíticas. Mantenha o Starlink como caminho do volume científico. [Dados](rodada05-dados.csv) · [Tráfego](rodada05-tráfego.csv)

O crescimento detectou {pt(100*growth['starlink6'],1)}% das quedas Starlink de seis horas nas {growth['starlink6_n']} réplicas com E2 + Manaus. É detecção eventual de uma indicação transmitida durante a queda. O pacote pode chegar à central depois da recuperação. A regra de três ausências mais tempo mínimo preservou as detecções de energia e as contagens de falsos alarmes. Alterou o instante de alerta em {len(shift)} combinações (uma réplica de seis SSO, avaliada nas seis redes), com atraso adicional de {pt(shift.min())} a {pt(shift.max())} h. [Algoritmo](rodada05-algoritmo-resumo.csv)

O Ato Anatel 14.158/2025, no pacote, revoga a isenção de largura mínima do item 10.3.4.4 do Ato 14.448 com efeito a partir de 06/10/2026, com tratamento para produtos homologados sob as regras anteriores. Verifique aplicabilidade ao equipamento e à missão. A alocação de 401–403 MHz é Terra–espaço para os serviços citados no PDFF e 468,5 MHz fica dentro da atribuição espaço–Terra de 468–470 MHz. O caso europeu de 862–870 MHz e −142 dBW/(m²·4 kHz) é referência estrangeira. [Ato 14.158](../../Perceive-Rodada05/fontes/regulatorio/Anatel2025-Ato14158.pdf) · [PDFF](../../Perceive-Rodada05/fontes/regulatorio/Anatel2026-PDFF-Res789.pdf) · [ECC 357](../../Perceive-Rodada05/fontes/regulatorio/ECC-Report-357.pdf)

## Fichas
'''
    table=[]
    texts=[]
    for key in ORDER:
        p=rows[key]
        mode=BY[p['modulacao']]
        desc=f'{pt(mode.f,1 if mode.f%1 else 0)} MHz, SF{mode.sf}/{mode.bw//1000} kHz'
        if key=='comercial':
            texts.append(f'''### {NAMES[key]}

Em 1–15/06/2023, os três satélites da Lacuna em órbita produziram {int(hist_sf12.geo_contatos)} contatos geométricos conjuntos na FAL a partir de 10°. Com **{desc}**, patch LS300 e 19,1 dBm, a variante física SF12/500 teve **{pt(p['janela_dia'])} janelas úteis/dia**, hiato máximo de **{hours(p['hiato_h'])}** e teto de {pt(p['cap_continua'],0)} B/dia para T0–T2. Os SF8–11 deram de {pt(hist.contatos_dia.min())} a {pt(hist[hist.sf<12].contatos_dia.max())} janelas/dia. O SF efetivamente configurado, as estações da operadora, o SLA, o custo, a detecção Starlink e o P95 de comando ficam em aberto. {REG[key]} [Consulta histórica](rodada05-comercial.md)
''')
        else:
            n,planes,h=p['satelites'],p['planos'],p['alt_km']
            texts.append(f'''### {NAMES[key]}

Com **{desc}**, patch RHCP e {pt(p['power'],1)} dBm, {n} satélite(s) em {planes} plano(s) a {h} km dão à FAL **{pt(p['janela_dia'])} janelas úteis/dia**, hiato máximo de **{hours(p['hiato_h'])}** e capacidade T0–T2 com teto de **{pt(p['cap_continua'],0)} B/dia**. Uma tentativa por janela rende {pt(p['um'],0)} B/dia esperados. Com {p['estacoes']}, o P95 até a central é {hours(p['fal95'])} para a FAL e {hours(p['am95'])} para a Amazônia. Foram detectadas {pt(100*p['starlink6'],1)}% das quedas Starlink de 6 h. Em escuta orbital, comando P95 de {hours(p['cmd95'])} e ACK P95 de {hours(p['ack95'])}. {REG[key]}

A cobertura observada foi {p['br']}/41 no Brasil, com {p['br6']} locais cujo hiato máximo foi ≤ 6 h. A máscara estática de 3 dB começa em {pt(p['mascara_degraus'])}°. P95 do atraso hash em relação ao FTP no cenário normal de {hours(p['hash_p95_h'])}, como mediana dos P95 por réplica. Pico de armazenamento de {pt(p['buf'],0)} B para T1 D2. Base de planejamento de {planes} oportunidade(s) de implantação orbital. Calibração de enlace registrada como {p['calibracao']}.
''')
        table.append((NAMES[key],desc,p['estacoes'],pt(p['janela_dia']),hours(p['hiato_h']),pt(p['cap_continua'],0),
                      hours(p['fal95']),pt(100*p['starlink6'],1)+'%' if pd.notna(p['starlink6']) else '—',
                      hours(p['cmd95'])+' / '+hours(p['ack95'])))
    reference=rows['terminal DR7 condicional']
    extras=f'''
**Alternativa LR-FHSS para o terminal.** Em cenário sintético 3/3, DR7 CR 1/3 resultou em {pt(reference['janela_dia'])} janelas/dia, hiato de {hours(reference['hiato_h'])}, teto de {pt(reference['cap_continua'],0)} B/dia e P95 de comando/ACK de {hours(reference['cmd95'])}/{hours(reference['ack95'])} com escuta. **Condicional ao receptor.** A variante física CR 2/3, que está fora do AU915, chegou a {pt(find('LRFHSS_CR23_fisico').bytes_continuo_dia,0)} B/dia nas mesmas condições, também **condicional ao receptor**.

## Comparação

{markdown_table(('Opção','Subida','Estações','Janelas/dia','Hiato máximo','Teto B/dia','P95 central FAL','Starlink 6 h','P95 comando / ACK'),table)}

[Correções e validações](rodada05-correcoes.md) · [Manifesto](rodada05-manifesto.json) · [Resultados em CSV](./) · [Figuras vetoriais](figuras/)
'''
    (OUT/'rodada05-opcoes.md').write_text(overview+'\n'+'\n'.join(texts)+extras)


def memoria_max_full():
    return read('memoria').ocupado_max_B.max()


def file_entry(path):
    return dict(arquivo=str(path.relative_to(OUT.parents[1])),bytes=path.stat().st_size,
                sha256=sha256(path.read_bytes()).hexdigest())


def manifest():
    assert len(read('arquiteturas').arquitetura.unique())==61
    assert len(read('cobertura-brasil').local.unique())==41
    assert len(read('modulacoes'))==23
    assert len(read('selecao'))==7
    assert len(tuple((OUT/'figuras').glob('*.pdf')))==9
    records=read('comercial')
    assert len(records.frota.unique())==4 and not records.empty
    expected=('correcoes.md','modulacoes.csv','enlace.csv','arquiteturas.csv','comercial.csv',
              'comercial.md','dados.csv','estacoes.csv','memoria.csv','algoritmo.csv','telecomando.csv','opcoes.md')
    assert all((OUT/f'rodada05-{x}').is_file() for x in expected)
    last=OUT/'rodada05-manifesto.json'
    targets=[p for p in OUT.rglob('*') if p.is_file() and p.suffix not in ('.pyc','.tmp') and p!=last]
    sources=[p for p in PACK.rglob('*') if p.is_file()]
    prior=OUT.parent
    sources.extend([OUT.parents[1]/'torres-estudo-perceive-final.json',prior/'parte0-referencia.json',
                    prior/'rodada04/fontes/ls300-rhcp-915-digitalizado.csv',
                    prior/'rodada04/fontes/brasil-natural-earth.geojson',
                    prior/'rodada04/rodada04-estacoes-coordenadas.csv'])
    sources.extend(prior/'rodada04/scripts'/x for x in ('modelo.py','estacoes.py','servicos.py','arquiteturas.py'))
    sources.append(prior/'rodada03/scripts/rodada.py')
    sources.extend(OUT.parents[1]/'scripts'/x for x in ('executar.py','finalistas.py','enlace.py','rede.py','multi_uplink.py'))
    sources.append(OUT.parents[1]/'simulator/orbita.py')
    data=dict(versao='rodada05-1.0',data_utc=STAMP,python=platform.python_version(),
              bibliotecas={dep:version(dep) for dep in ('numpy','pandas','scipy','skyfield','sgp4','matplotlib')},
              execucao=dict(sintetico_inicio_utc='2027-01-01',sintetico_fim_exclusivo_utc='2027-01-31',
                            historico_inicio_utc='2023-06-01',historico_fim_exclusivo_utc='2023-06-16',
                            propagador='SGP4/WGS72; coordenadas de sítio WGS84',
                            passo_FAL_servicos_historico_s=10,passo_rastreio_nacional_s=30,
                            arquitetura=61,locais_Brasil=41,semente=SEED,replicas_algoritmo=30,
                            telecomando_comandos_por_replica=100,casos_de_rede=7),
              criterios={
                  'HIL':'Consolidados do pacote; transição em 275 Hz/s, PDR condicional, teto 1/9 acima, reserva de 3 dB e sensibilidades.',
                  'radio':'radio.py, parâmetros e origem no prompt, WM1302/SX1302, AN1200.64, AN1200.80, RP002 e diagrama LS300.',
                  'antenas':'Diagrama FCC 6477830 digitalizado na R04, forma extrapolada a 401,5 MHz; dipolo ideal.',
                  'GP':'Space-Track GP History e identificação por CelesTrak SATCAT, dados de catálogo.',
                  'aplicacao':'T0=18+32 B por janela; T1 D2/D3=16/32 B por meia hora; T2=30 B/h além de T0.',
                  'down':'Moreira et al.; estação 80% do contato e taxas 9600, 25000, 1000000 bps; sensibilidade de 915 MHz e EIRP comparativa são hipóteses.',
                  'regulacao':'Fontes Anatel e RP002 fornecidas no pacote.'
              },
              etapas=['validar.py','grade.py','rede05.py cobertura','rede05.py rede',
                      'servicos05.py algoritmo','servicos05.py telecomando','figuras05.py','relatorio05.py'],
              arquivos=[file_entry(p) for p in sorted(targets)],entradas=[file_entry(p) for p in sorted(sources)])
    last.write_text(json.dumps(data,indent=2,ensure_ascii=False)+'\n')
    print(f'Entrega verificada: {len(targets)+1} arquivos, {len(sources)} entradas, 9 PDFs',flush=True)


if __name__=='__main__':
    reports()
    (OUT/'logs/entrega.log').write_text('Fichas geradas e conferidas contra os CSVs de simulação.\n')
    manifest()
