"""Tabelas, figuras e parecer da v2."""
from pathlib import Path
import json
from hashlib import sha256
import platform

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter
import numpy as np
import pandas as pd
from shapely.geometry import shape

OUT=Path(__file__).resolve().parent
ROOT=OUT.parents[2]
DATA=OUT.parent/'cerrado/dados'
FIG=OUT/'figuras'
INK=['#29719f','#a44e34','#2f795c','#855698','#a37535','#62677b']
FMT=FuncFormatter(lambda x,_:f'{x:g}'.replace('.',','))
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':9,'axes.spines.top':False,
                     'axes.spines.right':False,'pdf.fonttype':42})
PARTS={'cenarios':'cenarios.csv','perdas':'torres-perdas.csv','intervalos':'sensores-intervalos.csv',
       'sessoes':'sessoes.csv','avisos':'avisos.csv','recuperacao':'recuperacao.csv','rajadas':'rajadas.csv',
       'aproveitamento':'aproveitamento.csv','escala':'escala-torres.csv','concessoes':'concessoes-torres.csv','janelas_escala':'janelas-escala.csv'}


def merge():
    for label,name in PARTS.items():
        files=sorted((OUT/'partes').glob(f'*/{label}.csv'))
        if files:
            pd.concat([pd.read_csv(f) for f in files],ignore_index=True).to_csv(OUT/name,index=False,float_format='%.7g')
    return pd.read_csv(OUT/'cenarios.csv')


def axes(ax,x,y):
    ax.set(xlabel=x,ylabel=y)
    ax.yaxis.set_major_formatter(FMT)
    ax.grid(alpha=.22)
    ax.set_axisbelow(True)


def save(fig,name):
    fig.tight_layout(pad=1.2)
    fig.savefig(FIG/f'{name}.pdf')
    plt.close(fig)


def series(ax,df,col):
    for i,(k,z) in enumerate(df.groupby('politica',sort=False)):
        if k not in ('S0','S1','S2','S3','R2'):
            continue
        z=z.sort_values('populacao')
        ax.plot(z.populacao,z[col],marker='o',lw=1.6,color=INK[i%len(INK)],label=k)
    ax.set(xscale='log',xticks=[100,200,1000,3000])
    ax.xaxis.set_major_formatter(FMT)


def figures(data,winner):
    main=data.query("orbita=='crescimento' and n==10 and not nativa and freq_MHz==915")
    picks=main.query("variante in ['principal','pareado'] and politica in ['S0','S1','S2','S3','R2']")
    df=picks.groupby(['populacao','politica'],sort=False).mean(numeric_only=True).reset_index()
    refs=main.query("politica=='R1' and protecao==@winner and populacao==100").health_FAL_pct
    fig,ax=plt.subplots(figsize=(7.3,4.2))
    series(ax,df,'health_FAL_pct')
    ax.axhline(refs.mean(),linestyle='--',color='#343434',label='R1 da proteção selecionada')
    axes(ax,'Sensores instalados','Health checks da FAL entregues (%)')
    ax.set(ylim=(0,103))
    ax.legend(frameon=False,ncol=3)
    save(fig,'01-fal-populacao')

    f=pd.read_csv(OUT/'torres-perdas.csv')
    f=f.query("orbita=='crescimento' and populacao==3000 and n==10 and grupo=='rede' and variante=='protecao'")
    f=f.groupby('protecao').mean(numeric_only=True)
    causes=['sem_vaga','geometria','margem','offset','taxa','prob_HIL','demodulacao','preambulo','sobreposicao']
    captions=['Sem vaga','Geometria','Margem','Desvio estático','Taxa Doppler','HIL','Demodulação','Preâmbulo','Sobreposição']
    fig,ax=plt.subplots(figsize=(7.,4.2))
    columns=np.zeros(len(f))
    for i,col in enumerate(causes):
        ax.bar(f.index,f[col],bottom=columns,label=captions[i],color=INK[i%len(INK)],
               hatch='' if i<6 else '//')
        columns+=f[col].to_numpy()
    axes(ax,'Proteção testada','Health checks da rede perdidos no mês')
    ax.legend(frameon=False,ncol=3,fontsize=8)
    save(fig,'02-perdas-torre')

    fig,a=plt.subplots(1,2,figsize=(10,4.2),sharex=True)
    for ax,p in zip(a,(50,95)):
        series(ax,df,f'sensor_intervalo_p{p}_h')
        axes(ax,'Sensores instalados',f'Intervalo P{p} entre entregas (h)')
    a[0].legend(frameon=False,ncol=2)
    save(fig,'03-intervalos-sensores')

    fig,a=plt.subplots(1,3,figsize=(12,4),sharey=True)
    for ax,h in zip(a,(6,12,24)):
        series(ax,df,f'pct_sensor_{h}h')
        axes(ax,'Sensores instalados',f'Entrega em janelas de {h} h (%)')
    a[0].legend(frameon=False,ncol=2)
    save(fig,'04-entrega-6-12-24h')

    fig,ax=plt.subplots(figsize=(8.4,2.2))
    labels=['Avisos','Torres','Sensores','Disputa']
    if winner=='PF':
        tracks=[(0,12,1,0),(12,48,3,1),(12,42,1,2),(54,6,1,3)]
    else:
        tracks=[(0,12,1,0),(12,12,1,1),(24,30 if winner=='PTF' else 32,1,2),
                (54 if winner=='PTF' else 56,6 if winner=='PTF' else 4,1,3)]
    for s,d,y,k in tracks:
        ax.broken_barh([(s,d)],(y-.28,.56),facecolors=INK[k])
        ax.text(s+d/2,y,labels[k],ha='center',va='center',color='white',fontsize=8)
    ax.set(xlim=(0,60),ylim=(.4,3.5 if winner=='PF' else 1.6),yticks=[])
    axes(ax,'Segundos desde o início da sessão','')
    save(fig,'05-ciclo')

    geo=shape(json.loads((DATA/'cerrado.geojson').read_text())).simplify(.018,preserve_topology=True)
    fig,ax=plt.subplots(figsize=(8.3,6.7))
    for poly in geo.geoms if hasattr(geo,'geoms') else [geo]:
        if poly.geom_type=='Polygon':
            p=np.asarray(poly.exterior.coords)
            ax.fill(*p.T,fc='#eef1eb',ec='#7e9382',lw=.6)
    pilots=pd.read_csv(OUT/'piloto-100.csv')
    for i,(g,z) in enumerate(pilots.groupby('grupo')):
        ax.scatter(z.lon,z.lat,c=INK[i%len(INK)],s=27,label=f'Setor {g+1}',edgecolors='white',lw=.4)
    ax.scatter(-47.9175,-15.9538,marker='*',c='#222531',s=88,label='FAL')
    ax.set(aspect='equal')
    axes(ax,'Longitude (°)','Latitude (°)')
    ax.legend(frameon=False,ncol=2)
    save(fig,'06-mapa-piloto')


def pt(v,d=1):
    return f'{v:,.{d}f}'.replace(',','\u202f').replace('.',',') if np.isfinite(v) else '—'


def table(cols,rows):
    ret=['| '+' | '.join(cols)+' |','| '+' | '.join(['---']*len(cols))+' |']
    ret+=['| '+' | '.join(str(x) for x in row)+' |' for row in rows]
    return '\n'.join(ret)


def build_report(data,winner):
    scope=data.query("orbita=='crescimento' and n==10 and not nativa and freq_MHz==915")
    branch=scope.query("variante in ['principal','pareado'] and politica in ['S0','S1','S2','S3','R2']")
    av=branch.groupby(['populacao','politica','protecao'],sort=False).mean(numeric_only=True).reset_index()
    av.to_csv(OUT/'resumo.csv',index=False,float_format='%.7g')
    protect=scope.query("variante=='protecao'").groupby(['populacao','protecao'])[
        ['health_FAL_pct','health_rede_pct','colisoes_torre','queda_FAL_pp','torre_sem_vaga']].mean().reset_index()
    matched=branch[branch.politica.isin(['S0','S1','S2','S3'])].groupby(['populacao','politica','protecao']).agg(
            col=('colisoes_torre','max'),fal=('health_FAL_pct','mean'),entregas=('sensor_recebidas_dia','mean'),
            aviso=('aviso_s_dia','mean'),rec=('recuperacao_s_dia','mean'),j24=('pct_sensor_24h','mean')).reset_index()
    keys=['populacao','politica','protecao']
    bests={}
    for n in (100,3000):
        row=matched.query("populacao==@n and col==0").sort_values(['entregas','j24'],ascending=False)
        bests[n]=row.iloc[0]
    b100,b3000=bests[100],bests[3000]
    s1=scope.query("politica=='S1' and variante=='principal' and populacao==3000")
    best_alloc=protect[protect.protecao==winner]
    geo=pd.read_csv(OUT/'aproveitamento.csv')
    geo_estendida=geo.query("n==10 and populacao==3000 and variante=='visibilidade_grupos'").iloc[0]
    geo=geo.query("orbita=='crescimento' and n==10 and populacao==3000 and politica=='S2' and variante=='principal'").iloc[0]
    flags=pd.read_csv(OUT/'rajadas.csv')
    fs=[]
    for (p,n),r in flags.groupby(['politica','vagas']):
        fs.append((p,n,len(r),pt(100*r.notificou_1h.mean()),pt(100*r.notificou_6h.mean()),
                   pt(100*r.notificou_24h.mean()),pt(r.primeira_h.replace(np.inf,np.nan).median(),2)))
    scale=data.query("variante=='escala'").groupby(['n','politica'],sort=False).mean(numeric_only=True).reset_index()
    demand=pd.read_csv(OUT/'janelas-escala.csv')
    peak=[]
    for (n,p),v in demand.groupby(['n','estrategia']):
        peak.append((int(n),p,int(v.demanda_pico.max()),int((v.demanda_pico>v.vagas).sum()),
                     int(((v.demanda_pico>v.usadas)&(v.usadas<v.vagas)).sum())))
    scale_rows=[(v.n,v.politica,pt(v.health_FAL_pct),pt(v.health_rede_pct),pt(v.torre_sem_vaga,0),
                 pt(v.torre_espera_p95_s),pt(v.sensor_recebidas_dia,0)) for v in scale.itertuples()]
    rec=pd.read_csv(OUT/'recuperacao.csv')
    rec=rec.query("orbita=='crescimento' and populacao==3000 and freq_MHz==915 and not nativa")
    rn=[]
    for r,v in rec.groupby('rec'):
        n=scope.query("populacao==3000 and politica=='S2' and rec==@r and ppm==20 and payload_B==7 and sens_beacon_dBm==-132")
        found=v[~v.censurado].tempo_s/3600
        rn.append((r,len(v),int(v.censurado.sum()),pt(found.median()),pt(found.quantile(.95)),
                   pt(n.recuperacao_s_dia.mean(),2)))
    gates=data.query("variante=='aviso_fisico_torre'").groupby(['n','populacao','sens_beacon_torre_dBm','politica'],sort=True).mean(numeric_only=True).reset_index()
    gate_rows=[(int(r.n),int(r.populacao),int(r.sens_beacon_torre_dBm),r.politica,pt(r.health_FAL_pct),
                pt(r.health_rede_pct),pt(r.torre_sem_vaga,0),pt(r.colisoes_torre,0)) for r in gates.itertuples()]
    legal=data.query("orbita=='crescimento' and n==10 and freq_MHz==401.5 and populacao==3000")
    comparison=[(p,pt(y.sensor_recebidas_dia.mean(),0),pt(y.health_FAL_pct.mean()),
                 pt(y.sensor_pct_chamada.mean())) for p,y in legal.groupby('politica')]
    raw=scope.query("populacao==3000 and politica in ['R2','S0'] and variante=='pareado'")
    config=dict(versao='coordenacao-v2-1.0',semente=20261127,replicas=3,epoch='2027-01-01T00:00:00Z',
                fim_exclusivo='2027-01-31T00:00:00Z',radio='SGP4/WGS72; sensores WGS84; mesma geometria NEWSim',
                protecao=winner,clock_ppm=[0,20,50],hipoteses=dict(erro_orbital_s_por_dia=5,sincronismo_S3_s=3600,
                    beacon_923_3_EIRP_dBm=29.2,beacon_sens_dBm=[-132,-134],ciclo_s=60,
                    reserva_aviso_s=12,torres_PT_s=12,sensores_PT_s=36,
                    captura_dB=6,reserva_dB=3,escolha_piloto_nativa_semente_incremento=81))
    (OUT/'config.json').write_text(json.dumps(config,indent=2,ensure_ascii=False)+'\n')
    p1=pd.read_csv(OUT/'piloto-100.csv')
    pn=pd.read_csv(OUT/'piloto-nativo.csv')
    ptable=lambda f:', '.join(f'{k}: {v}' for k,v in f.estrato.value_counts().items())
    out=f'''# Coordenação v2 — torres prioritárias e sensores a bateria

## Conclusão

1. A proteção selecionada pelo piloto foi **{winner}**. Os resultados distinguem colisão, propagação e falta de vaga.
2. Com **100 sensores**, o melhor arranjo pelo total entregue/dia, com zero colisões observadas nas torres, foi **{b100.politica} + {b100.protecao}**, com **{pt(b100.entregas,0)} mensagens/dia** na população e entrega FAL de **{pt(b100.fal)}%**.
3. Com **3.000 sensores**, esse critério selecionou **{b3000.politica} + {b3000.protecao}**, com **{pt(b3000.entregas,0)} mensagens/dia** e FAL de **{pt(b3000.fal)}%**.
4. Os sensores das duas opções acima gastaram, respectivamente, **{pt(b100.aviso+b100.rec,2)} s/dia** e **{pt(b3000.aviso+b3000.rec,2)} s/dia** em escuta simulada. Aquisição GNSS e consumo elétrico do nó estão fora dessa métrica.
5. Os resultados de alertas e da expansão para 41 e 57 locais estão nas tabelas abaixo. O destino simulado é a recepção a bordo.

## Controles, órbitas e hipóteses

- Crescimento SSO500_N3P3_R60 e demonstrador SSO550_N1P1, mesmo mês de janeiro de 2027, fim exclusivo, SGP4 e máscara individual de 10°. Sensores aninhados de 100, 200, 1.000 e 3.000. FAL mais nove pontos do cadastro no caso principal.
- A reprodução arquivada usou 11 B com resumo diário, recebendo **36.592 e 36.409** mensagens nas réplicas 0 e 1. R0 reproduziu **86,4% na FAL e 84,2% na rede**. O FSPL de validação a 550 km e 923,3 MHz foi **146,562 dB**. [Validação](validacao-base.csv)
- A v2 gera um dado no instante da vaga. Com aviso, a geração depende de escuta bem-sucedida. Os modelos sem aviso usam a agenda ou probabilidades de geração por oportunidade. A validação arquivada permanece à parte. Comparando a carga de S2, o p igualado foi **{pt(100*raw.p_solicitado.mean(),3)}%** na população de 3.000. Há também contraste com p = 5%.
- A subida principal usa SF12/125 a 915 MHz, com 7 B de aplicação na rotina e 11 B na flag. Em 11 B de rotina há uma sensibilidade. Sensores a 19,1 dBm, torres a 22 dBm e antena patch do LS300 no pior corte. O receptor do Cerrado fornece a captura de 6 dB e oito caminhos de demodulação. A banda regulatória e a resposta transferida da bancada de 868,1 MHz são hipóteses de projeto.
- O aviso físico usa descida de 923,3 MHz, SF12/500, EIRP de 29,2 dBm como hipótese, patch, 3 dB de perdas de implementação/polarização e 3 dB de reserva. As sensibilidades de −132 e −134 dBm vêm do LR1120, pp. 20–21. O corte é por margem calculada e elevação, sem curva probabilística de erro do beacon. As três cópias podem falhar juntas no mesmo trecho do enlace. [Datasheet local](../../../Perceive-Rodada05/fontes/datasheets/Semtech2025-LR1120-datasheet.pdf)
- Relógio de 0, 20 ou 50 ppm, distribuição uniforme do erro assinado entre os limites e guarda de 20 ms para propagação, hipótese. No caso com aviso o tempo é reacertado na sessão. Para S3, assume-se sincronização GNSS horária e erro de borda de visibilidade crescendo até 5 s por dia desde a atualização orbital semanal. Essas hipóteses não medem o custo de um fix GNSS. Transmissões que não cabem na guarda são bloqueadas antes de ocupar a vaga.

### Piloto e vegetação

Piloto de 100 pontos do cadastro: {ptable(p1)}. Variante de 100 em vegetação nativa: {ptable(pn)}. A classificação é geográfica. Os ensaios usam o mesmo orçamento de rádio e não imputam atenuação por classe de vegetação. [Mapa](figuras/06-mapa-piloto.pdf)

## Torres e disponibilidade de vagas

{table(('Sensores','Proteção','FAL (%)','Rede (%)','Quadros de torre com colisão observada','Δ FAL vs só torres (p.p.)','Quadros sem vaga'),[(r.populacao,r.protecao,pt(r.health_FAL_pct),pt(r.health_rede_pct),pt(r.colisoes_torre,0),pt(r.queda_FAL_pp,2),pt(r.torre_sem_vaga,0)) for r in protect.itertuples()])}

A comparação relativa usa o controle sem sensores de **cada proteção**, porque o orçamento de vagas muda. O intervalo de confiança é por bootstrap de 30 dias, 500 reamostragens, pareando os quadros originalmente planejados. As três réplicas usam a mesma referência determinística das torres e sementes distintas para os sensores. Em `torres-perdas.csv`, a colisão observada em um receptor é contabilizada ainda que haja recepção em outro. As parcelas de falha do quadro na missão são exclusivas, selecionando a etapa mais avançada atingida entre os receptores. Perdas de guarda e falta de vaga são registradas fora das causas RF. P-F pressupõe isolamento entre canais. As vagas são serializadas por rádio de cada torre. [Perdas e ICs](torres-perdas.csv) · [Figura](figuras/02-perdas-torre.pdf)

## Agendamento dos sensores

Agrupamento espacial por bisseção em área equivalente, com grupos equilibrados pelo número de vagas e máscara calculada no próprio sensor. A agenda testa todos os minutos em que há oportunidade. Cada satélite convoca um grupo por minuto e grupos que acabaram de ser chamados aguardam 15 min antes de disputar nova vaga, hipótese para evitar chamadas repetidas no mesmo contato. Essa regra pode omitir um segundo encontro muito próximo. A agenda usa também a contagem prevista de sensores com margem para ouvir o beacon e pode adiar a chamada em um minuto para aproveitar uma melhoria de sinal. A seleção avalia a margem individual a 923,3 MHz na cópia intermediária do aviso, e a recepção é depois definida nas três cópias. A variante de sensibilidade do rádio mantém essa mesma regra de agenda. Grupos que não cabem no orçamento podem ficar sem chamada. Para 3.000 nós, no caso S2, foram **{pt(geo.visibilidade_sat_min/30)} min-sat/dia** visíveis e **{pt(geo.ociosos_sat_min/30)} min-sat/dia** sem sessão. Média de **{pt(geo.tentativas_sessao_media,2)}** e pico de **{int(geo.tentativas_sessao_max)}** tentativas por sessão, capacidade de **{int(geo.capacidade)}** na rotina. Em **{int(geo_estendida.oportunidades_grupos)}** oportunidades de grupo e satélite, **{int(geo_estendida.contatos_sem_chamada)}** ficaram sem chamada. [Aproveitamento](aproveitamento.csv)

{table(('População','Política','FAL (%)','Colisões','Recebidas/chamadas (%)','Intervalo P95 (h)','Sensor-janelas 24 h com entrega (%)','Escuta (s/dia)'),[(r.populacao,r.politica,pt(r.health_FAL_pct),pt(r.colisoes_torre,0),pt(r.sensor_pct_chamada),pt(r.sensor_intervalo_p95_h),pt(r.pct_sensor_24h),pt(r.aviso_s_dia+r.recuperacao_s_dia,2)) for r in av.itertuples()])}

Para S0/R2 o denominador da coluna de entrega é a geração aleatória. Para S3, a chamada é uma vaga prevista pela agenda. Para S1/S2 é o número de vagas candidatas individuais levantadas pela agenda, incluindo falhas de recepção do aviso. Intervalos usam as entregas consecutivas de cada nó. As janelas de 6, 12 e 24 h são blocos fixos em UTC e o denominador inclui todos os sensores e todos os blocos. A tabela não imputa latência inexistente a sensores sem duas entregas. [Intervalos individuais](sensores-intervalos.csv) · [Resumo](resumo.csv)

### Recuperação do aviso no cenário de 3.000

{table(('Regra','Episódios','Censurados','Recuperação P50 (h)','Recuperação P95 (h)','Escuta de recuperação (s/dia)'),rn)}

O aviso carrega os dois próximos horários de chamada. Nesta implementação, o rastreio de recuperação é avaliado nas próximas sessões atribuídas ao grupo. Rec-A usa o segundo horário guardado após a primeira perda e passa a usar Rec-B quando erra também o segundo horário. Rec-B cobra 30 s por passagem prevista durante a recuperação. Uma diferença de previsão maior que 9 s impede a recepção nessa janela de 30 s na aproximação usada. Rec-C cobra a escuta de toda a janela geométrica no período de recuperação. O estado volta ao normal em uma sessão útil do grupo. Essa é uma simulação de oportunidades, ainda sem fase de aquisição em bancada. [Episódios](recuperacao.csv) · [Avisos previstos](avisos.csv)

## Rajadas

Seis instantes durante a janela original da FAL, com geração de flags por todos os sensores dentro de 150 km. Rotina e flags compartilham as mesmas sessões temporais, com 3 ou 6 vagas de disputa para as flags. Para manter o mesmo modelo de airtime no teste misto, a rotina nesse contraste também usa 11 B. As flags têm uma tentativa dentro de 48 h. O evento pode disparar escuta do nó no teste sintético.

{table(('Política','Vagas de disputa','Eventos incluindo réplicas','Até 1 h (%)','Até 6 h (%)','Até 24 h (%)','Primeira flag mediana (h)'),fs)}

[Resultados por evento](rajadas.csv)

## Contraste a 401,5 MHz

Em 401,5 MHz, sensores SF10, subida de torre SF12 e mesma hipótese de aviso. O quadro fica marcado como **sem calibração HIL**.

{table(('Política','Sensores recebidos/dia','FAL (%)','Recebidas/chamadas (%)'),comparison)}

LR-FHSS para a mesma rajada ficou pendente. Os scripts reaproveitados têm referência de airtime e de margem da Rodada 05. A avaliação de rajada depende de um receptor LR-FHSS com modelo de fragmentos, saltos e colisão próprio. Usar a captura de CSS produziria uma comparação sem base.

## Rede ampliada e chamadas por torre

{table(('Torres','Alocação','FAL (%)','Rede (%)','Quadros sem vaga','Espera P95 dos atendidos (s)','Mensagens de sensor/dia'),scale_rows)}

As 41 torres são os pontos brasileiros, e 57 inclui o catálogo completo. Todos concorrem com os mesmos 3.000 sensores. A vaga fixa recircula os IDs de torre pelo relógio. A chamada decide entre torres com quadros pendentes na janela conhecida, priorizando a FAL e depois o quadro mais antigo. O teste supõe conhecimento da fila a bordo ou por agenda comum. O aviso de concessão acrescenta três bytes por vaga, com tamanho testado contra o intervalo entre repetições. A hipótese de recepção das concessões pelas torres ainda é ideal. A fila conserva os quadros para a próxima janela útil da torre por até 24 h, hipótese. A saída por torre registra os quadros enviados fora da janela original e os que ficaram sem vaga até expirar ou atingir o fim da campanha. A descoberta de pendências sem informação prévia permanece aberta. [Métricas por torre](escala-torres.csv) · [Concessões](concessoes-torres.csv)

{table(('Torres','Alocação','Pico da demanda','Minutos com demanda superior às vagas','Minutos com pendência e vaga ociosa'),peak)}

Cada linha de demanda resume o pico de quadros aguardando e já atendidos no mesmo minuto, com visibilidade útil. A disponibilidade de vagas vale por minuto somando três canais. O instante de maior demanda pode variar por estratégia porque a fila altera os minutos seguintes. [Demanda por minuto](janelas-escala.csv)

### Sensibilidade ao aviso nas torres

A matriz principal usa autorização ideal nas torres para isolar o efeito de colisões. O cenário a seguir exige que a torre possa receber ao menos um dos três avisos físicos comuns da sessão, com o orçamento do LR1120 também aplicado à torre por hipótese. A disponibilidade do aviso e a espera até uma vaga passam a restringir a entrega. As perdas desse filtro aparecem como ausência de vaga autorizada, em conjunto com falta de espaço.

{table(('Torres','Sensores','Sens. beacon (dBm)','Alocação','FAL (%)','Rede (%)','Quadros sem vaga autorizada','Colisões'),gate_rows)}

## Reprodução

Use o ambiente da campanha do Cerrado. Rode `python validar_base.py`, `python executar.py protecao`, `python executar.py matriz --protecao {winner}`, `python executar.py escala --protecao {winner}`, `python executar.py controle --protecao {winner}` e `python relatorio.py`. A configuração e o manifesto identificam os insumos arquivados e os produtos gerados. Nenhuma etapa regrava campanhas anteriores.
'''
    (OUT/'relatorio.md').write_text(out)


def manifest():
    def meta(p):
        with p.open('rb') as f:
            h=sha256()
            for a in iter(lambda:f.read(1024*1024),b''):
                h.update(a)
        return dict(path=str(p.relative_to(ROOT)),bytes=p.stat().st_size,sha256=h.hexdigest())
    dependency_files=[OUT.parent/'cerrado'/x for x in ['manifesto.json','simulacao.py','preparar.py',
        'periodico-crescimento-cenarios.csv','dados/sensores.csv','dados/sensores-com-estratos.csv',
        'dados/torres-41.csv','dados/cerrado.geojson','dados/janelas-crescimento.npz','dados/janelas-demonstrador.npz']]
    dependency_files.extend([ROOT/'torres-estudo-perceive-final.json',ROOT/'results/rodada05/rodada05-manifesto.json',
                              ROOT/'results/rodada05/scripts/radio.py'])
    targets=[p for p in OUT.iterdir() if p.is_file() and p.name!='manifesto.json']+list(FIG.glob('*.pdf'))
    result=dict(versao='coordenacao-v2-1.0',python=platform.python_version(),
                entradas=[meta(p) for p in sorted(dependency_files)],produtos=[meta(p) for p in sorted(targets)])
    (OUT/'manifesto.json').write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n')


def main():
    data=merge()
    w=(OUT/'protecao-selecionada.txt').read_text().strip()
    assert set(data.query("variante=='escala'").n)=={41,57}
    assert len(pd.read_csv(OUT/'rajadas.csv'))==72
    assert len(data.query("variante=='principal' and politica=='S2' and freq_MHz==915 and n==10"))>=24
    figures(data,w)
    assert len(list(FIG.glob('*.pdf')))==6
    build_report(data,w)
    manifest()


if __name__=='__main__':
    main()
