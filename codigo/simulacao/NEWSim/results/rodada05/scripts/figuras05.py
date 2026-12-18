"""Figures vectoriais da campanha final, a partir dos CSVs simulados."""
import json
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter, LogLocator

from rede05 import *

PALETTE=['#17634e','#28568b','#a54c25','#744877','#846222','#a33154']
FMT=FuncFormatter(lambda x,_: f'{x:g}'.replace('.',','))
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':10,'axes.spines.top':False,
                     'axes.spines.right':False,'pdf.fonttype':42,'axes.titleweight':'bold',
                     'text.color':'#20323b','axes.labelcolor':'#20323b','savefig.facecolor':'white'})
FIG=OUT/'figuras'


def read(name):
    return pd.read_csv(OUT/f'rodada05-{name}.csv')


def axis(ax,x,y,title=''):
    ax.set(xlabel=x,ylabel=y)
    if title:
        ax.set_title(title,loc='left',pad=10)
    ax.grid(alpha=.22)
    ax.set_axisbelow(True)
    ax.yaxis.set_major_formatter(FMT)
    ax.xaxis.set_major_formatter(FMT)


def save(fig,name,source):
    fig.text(.06,.026,source,fontsize=7.8,color='#4e616d')
    fig.savefig(FIG/f'{name}.pdf')
    plt.close(fig)


def geometry():
    angles=np.linspace(5,90,341)
    geo=loss(slant(550,angles),915)-loss(550,915)
    ref=gain(np.array([90]),'patch','pior')[0]
    all_losses=(geo,geo+ref-gain(angles,'patch','positivo'),
                geo+ref-gain(angles,'patch','negativo'),geo+ref-gain(angles,'vertical'))
    names=['Só geometria','Patch, corte +','Patch, corte −','Dipolo vertical']
    write([dict(elevacao_deg=e,perda_geometria_dB=a,perda_patch_positivo_dB=b,
                perda_patch_negativo_dB=c,perda_dipolo_dB=d,altitude_km=550)
           for e,a,b,c,d in zip(angles,*all_losses)],'rodada05-perda-adicional.csv')
    fig,ax=plt.subplots(figsize=(8.5,4.6))
    for j,(series,name) in enumerate(zip(all_losses,names)):
        ax.plot(angles,series,c=PALETTE[j],ls='--' if j==2 else '-',lw=2,label=name)
    axis(ax,'Elevação (°)','Perda adicional (dB)','Perda relativa ao patch no zênite a 550 km')
    ax.set(xlim=(5,90),ylim=(-1,32))
    ax.legend(frameon=False,loc='upper center',ncol=2)
    ax.annotate('Nulo no zênite',xy=(89.6,29),xytext=(67,25),fontsize=9,
                arrowprops={'arrowstyle':'->','color':PALETTE[3]})
    fig.subplots_adjust(left=.12,right=.96,top=.89,bottom=.19)
    save(fig,'perda-adicional-elevacao','ITU-R P.525 · FCC 6477830, p. 4 · geometria esférica e dipolo de meia onda')

    fig,(a,b)=plt.subplots(1,2,figsize=(10,4.9))
    bins=[0,2,4,6,8,10,13]
    axis(a,'Pacotes recebidos (%)','','Bancada com taxa < 275 Hz/s')
    a.barh(np.arange(6),100*P_LOSS[:-1],color=PALETTE[0],height=.56)
    a.set(xlim=(0,113),yticks=np.arange(6),yticklabels=[f'{x}–{y} dB' for x,y in zip(bins,bins[1:])])
    for i,(p,s) in enumerate(zip(P_LOSS[:-1],HIL.itertuples())):
        a.text(100*p+1,i,f'{s.recebidos}/{s.tentativas}',va='center',fontsize=8)
    a.invert_yaxis()
    axis(b,'Elevação (°)','Perda adicional (dB)','Curvas projetadas a 550 km')
    for j,(series,name) in enumerate(zip(all_losses,names)):
        b.plot(angles,series,c=PALETTE[j],ls='--' if j==2 else '-',lw=1.7,label=name)
    b.axhspan(8,13,color='#dca98e',alpha=.2,zorder=0)
    b.set(xlim=(5,90),ylim=(-1,26))
    b.yaxis.set_major_formatter(FMT)
    d=b.twinx()
    d.plot(angles,100*P_LOSS[np.searchsorted(L_BINS,all_losses[1],side='right')],
           color=PALETTE[5],lw=1.7,ls=':',label='PDR do patch +')
    d.set(ylabel='PDR HIL aplicado (%)',ylim=(0,105))
    d.spines['right'].set_visible(True)
    handles,labels=b.get_legend_handles_labels()
    fig.legend(handles+d.get_legend_handles_labels()[0],labels+d.get_legend_handles_labels()[1],
               loc='lower center',bbox_to_anchor=(.53,.075),ncol=5,frameon=False,fontsize=9)
    fig.subplots_adjust(left=.09,right=.92,bottom=.22,top=.89,wspace=.34)
    save(fig,'bancada-perda-adicional','pdr_perda_relativa.csv · avaliação da perda relativa, com boa SNR no zênite e taxa < 275 Hz/s')


def useful():
    e=read('enlace')
    s=e.query("alt_km==550 and cenario=='grade' and model!='semtech' or alt_km==550 and cenario=='grade' and not (sf==12 and bw_Hz==125000)")
    s=s[(s.power==22)&(s.cut=='pior')&(s.pol=='RHCP')]
    fig,ax=plt.subplots(figsize=(9,4.9))
    groups=[(915,125000),(915,500000),(401.5,125000),(401.5,250000)]
    for j,(f,bw) in enumerate(groups):
        a=s[(s.ant=='patch')&(s.frequencia_MHz==f)&(s.bw_Hz==bw)].sort_values('sf')
        ax.plot(a.sf,a.min_uteis_dia,marker='o',c=PALETTE[j],lw=1.8,
                label=f'{f:g} MHz · {bw/1000:g} kHz'.replace('.',','))
    axis(ax,'Fator de espalhamento (SF)','Minutos úteis por dia',
         'Tempo útil na FAL para um satélite SSO a 550 km')
    ax.set_xticks(range(7,13))
    ax.legend(frameon=False,loc='upper left',ncol=2)
    ax.set_ylim(top=max(ax.get_ylim()[1],20))
    fig.subplots_adjust(left=.11,right=.97,bottom=.18,top=.89)
    save(fig,'minutos-uteis-sf','Patch RHCP, 22 dBm, máscara de 10° · HIL só para SF12/125')

    fig,axes=plt.subplots(1,2,figsize=(10,4.8),sharey=True)
    for ax,(f,label) in zip(axes,((915,'915 MHz'),(401.5,'401,5 MHz'))):
        a=s[(s.frequencia_MHz==f)&(s.bw_Hz==125000)].sort_values('sf')
        for color,ant,display in zip(PALETTE,('patch','vertical'),('Patch RHCP','Dipolo vertical')):
            v=a[a.ant==ant]
            ax.plot(v.sf,v.min_uteis_dia,marker='o',lw=2,c=color,label=display)
        axis(ax,'Fator de espalhamento (SF)','Minutos úteis por dia' if f==915 else '',label)
        ax.set_xticks(range(7,13))
    axes[0].legend(frameon=False,loc='upper left')
    fig.suptitle('Comparação de antenas na FAL a 550 km',x=.085,y=.99,ha='left',weight='bold')
    fig.subplots_adjust(left=.09,right=.97,bottom=.17,top=.81,wspace=.1)
    save(fig,'patch-dipolo','22 dBm, máscara geométrica de 10°, polarização do satélite RHCP · BW 125 kHz')


def orbital():
    x=read('arquiteturas')
    s=x[(x.cenario=='nominal')&(x.modulacao=='AU915_SF12_BW125')&x.arquitetura.str.startswith('SSO500')]
    fig,ax=plt.subplots(figsize=(8.8,4.7))
    for k,n in enumerate((1,2,3,6)):
        v=s[s.satelites==n]
        ax.scatter(v.planos+(k-1.5)*.084,v.maior_hiato_h,s=55,
                   c=PALETTE[k],edgecolors='white',linewidths=.7,label=f'{n} sat.')
    v=s[s.arquitetura=='SSO500_N3P3_R60'].iloc[0]
    ax.annotate('3 satélites, RAAN Δ60°',(3.045,v.maior_hiato_h),xytext=(2.32,v.maior_hiato_h+3.25),
                arrowprops={'arrowstyle':'->','lw':.8},fontsize=9)
    axis(ax,'Planos orbitais','Maior hiato útil na FAL (h)','Um mês de órbitas SSO a 500 km')
    ax.set(xticks=[1,2,3],xlim=(.67,3.31))
    ax.legend(frameon=False,loc='upper right',ncol=2)
    fig.subplots_adjust(left=.12,right=.97,bottom=.18,top=.89)
    save(fig,'hiato-planos','SGP4 · SF12/125 em 915 MHz, 22 dBm, patch RHCP, HIL condicional e máscara de 10°')

    chosen=read('selecao')
    fig,ax=plt.subplots(figsize=(9.4,5.4))
    ax.set_xscale('log')
    opts=['demonstrador','crescimento','seis SSO','401 licenciado','teto regional','terminal tipo Lacuna']
    values=[]
    for label in opts:
        y=chosen[chosen.opcao==label].iloc[0]
        row=x[(x.arquitetura==y.arquitetura)&(x.modulacao==y.modulacao)&
              (x.cenario==('LS300_19dBm' if label=='terminal tipo Lacuna' else 'nominal'))].iloc[0]
        values.append(row.bytes_continuo_dia)
    labels=['Demonstrador','Crescimento','6 SSO','401,5 MHz','Teto regional','Terminal tipo Lacuna']
    ax.hlines(np.arange(len(opts)),10,values,color='#a5bcb0',lw=2)
    ax.scatter(values,np.arange(len(opts)),c=PALETTE[0],s=41,zorder=3)
    for text,point,k in [('T2 extra',720,1),('T1 D3 extra',1536,2),('T3',696000,3),('T4',7020000,4),('Bruto',207800000,5)]:
        ax.axvline(point,color=PALETTE[k],lw=1.1,ls='--')
        ax.text(point*1.07,5.88,text,rotation=28,c=PALETTE[k],fontsize=8)
    axis(ax,'Capacidade e demanda (B/dia)','', 'Capacidade contínua por opção e volume diário')
    ax.xaxis.set_major_locator(LogLocator(base=10,numticks=9))
    ax.xaxis.set_major_formatter(FuncFormatter(lambda x,_: f'{x:,.0f}'.replace(',',' ')))
    ax.set(xlim=(10,4e8),ylim=(-.5,6.65),yticks=range(len(opts)),yticklabels=labels)
    ax.invert_yaxis()
    fig.subplots_adjust(left=.22,right=.97,bottom=.15,top=.89)
    save(fig,'capacidade-demanda','Quadros consecutivos de 50 B de aplicação. T1 e T2 são acréscimos ao T0. T3, T4 e bruto analíticos.')


def downstream():
    e=read('estacoes')
    e=e.query("opcao=='crescimento' and trafego=='T1 D2' and mascara_down_deg==10 and taxa_util_bps==9600 and terminais==41 and buffer_MB==1")
    labels=['E1','E2','E2+Manaus','E2+Santa Maria','E3','E4']
    fig,ax=plt.subplots(figsize=(9.8,4.8))
    y=np.arange(len(labels))
    for k,g in enumerate(('FAL','Amazônia')):
        v=e[e.grupo==g].set_index('estacoes').reindex(labels)
        ax.plot(y,v.p95_h,marker='o',lw=2,c=PALETTE[k],label=g)
    axis(ax,'Rede de estações','Latência P95 até a central (h)','Crescimento · latência de T1 D2 por rede de estações')
    ax.set(xticks=y,xticklabels=labels)
    ax.legend(frameon=False)
    fig.subplots_adjust(left=.12,right=.97,bottom=.18,top=.89)
    save(fig,'latencia-estacoes','P95 entre entregues · T1 D2, 41 terminais, 9,6 kbit/s, máscara de 10°, 80% de cada contato')

    s=read('telecomando-resumo')
    s=s.query("opcao=='crescimento' and dr_down=='DR8' and estacoes=='E2+Manaus' and mascara_estacao==10"
              " and antena_torre=='patch' and eirp_down_dBm==29.2 and p_condicional_down==1")
    s=s.set_index('modo').reindex(['A','B','escuta_orbital'])
    y=np.arange(len(s))
    fig,ax=plt.subplots(figsize=(8.9,4.8))
    ax.barh(y-.17,s.entrega_p95_h,height=.31,label='Comando na torre',color=PALETTE[0])
    ax.barh(y+.17,s.ack_p95_h,height=.31,label='ACK na central',color=PALETTE[1])
    axis(ax,'Latência P95 (h)','','Crescimento · telecomando em DR8 e UnB + Vigo + Manaus')
    ax.set(yticks=y,yticklabels=['Classe A','Classe B','Escuta orbital'])
    ax.invert_yaxis()
    ax.legend(frameon=False)
    fig.subplots_adjust(left=.19,right=.97,bottom=.18,top=.89)
    save(fig,'telecomando-modos','DR8 a 923,3 MHz, EIRP de 29,2 dBm como hipótese · 3.000 comandos isolados por cenário')


def map_():
    path=OUT.parent/'rodada04/fontes/brasil-natural-earth.geojson'
    g=json.loads(path.read_text())
    polys=[g['coordinates']] if g['type']=='Polygon' else g['coordinates']
    fig,ax=plt.subplots(figsize=(10.2,6.5))
    for poly in polys:
        p=np.asarray(poly[0])
        ax.fill(p[:,0],p[:,1],facecolor='#e8f0eb',edgecolor='#708577',lw=.9)
    ax.scatter([s['longitude'] for s in BRAZIL],[s['latitude'] for s in BRAZIL],
               s=21,c='#659381',edgecolors='white',lw=.4,label='Locais brasileiros')
    ax.scatter(COORDS[1],COORDS[0],marker='*',s=165,c='#2d3034',edgecolors='white',lw=.6,zorder=7,label='FAL')
    shifts={'UnB':(10,-16),'Manaus':(-39,12),'Santa Maria':(-57,-17),'Santarém':(7,13),
            'Cerrado GO':(10,15),'Nordeste PE':(6,10)}
    for name,(lat,lon,_) in STATIONS.items():
        if name=='Vigo':
            continue
        ax.scatter(lon,lat,s=43,marker='D' if name=='UnB' else 's',
                   c=PALETTE[1] if name=='UnB' else PALETTE[2],edgecolors='white',lw=.6,zorder=6,
                   label={'UnB':'Estação UnB','Manaus':'Estações candidatas'}.get(name))
        ax.annotate(name,(lon,lat),xytext=shifts[name],textcoords='offset points',fontsize=8)
    axis(ax,'Longitude (°)','Latitude (°)','Estações e locais de envio estudados')
    ax.set(xlim=(-76,-31),ylim=(-36,7),aspect='equal')
    ax.legend(frameon=False,loc='lower left',fontsize=8)
    extra=fig.add_axes([.67,.65,.28,.22])
    outside=[s for s in CATALOG['sites'] if s['country']!='Brazil']
    extra.scatter([s['longitude'] for s in outside],[s['latitude'] for s in outside],
                  s=14,c='#659381')
    lat,lon,_=STATIONS['Vigo']
    extra.scatter(lon,lat,s=26,c=PALETTE[2],marker='s')
    extra.annotate('Vigo',(lon,lat),xytext=(5,-9),textcoords='offset points',fontsize=8)
    extra.set_title('Vigo e locais fora do Brasil',loc='left',fontsize=9)
    extra.set(xlim=(-180,180),ylim=(-75,90),xticks=[-150,0,150],yticks=[-45,0,45])
    extra.tick_params(labelsize=7)
    extra.grid(alpha=.2)
    fig.subplots_adjust(left=.09,right=.68,bottom=.12,top=.91)
    save(fig,'mapa-fal-locais-estacoes','Cadastro NEWSim e coordenadas R04 · Natural Earth 1:110 m, contorno do Brasil')


if __name__=='__main__':
    geometry()
    useful()
    orbital()
    map_()
    downstream()
