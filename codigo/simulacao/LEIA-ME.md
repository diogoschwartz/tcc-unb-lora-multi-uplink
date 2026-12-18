# Simulador

Simulador em Python que produziu todos os resultados de simulação do TCC. A árvore
NEWSim única preserva os imports relativos:

- `NEWSim/simulator/` e `NEWSim/scripts/`: núcleo (geometria orbital com SGP4, enlace, rede);
- `NEWSim/results/rodada05/scripts/`: configurações orbitais e de rádio, estações, tráfego,
  detecção de falhas, telecomandos e capacidade;
- `NEWSim/results/internet-climatica/cerrado/`: rede de sensores sem coordenação;
- `NEWSim/results/internet-climatica/coordenacao-v2/`: acesso coordenado pelo satélite.

`NEWSim/results/rodada03/scripts/rodada.py` e `NEWSim/results/rodada04/scripts/modelo.py`
são módulos importados pelos programas finais.

## Entradas

A recepção usa as curvas da bancada em `dados/processados/simulacao_bancada/`, geradas por
`codigo/ferramentas/pdr_perda_relativa.py`; o simulador as lê em
`NEWSim/Perceive-Rodada05/dados_bancada/` (copie-as para lá). Também são necessários:

- `NEWSim/torres-estudo-perceive-final.json` (cadastro de torres, não distribuído);
- `dados/alfacrux_gp_history.json`, ao lado da pasta `NEWSim/` (TLEs do AlfaCrux obtidos no Space-Track);
- `NEWSim/results/rodada04/fontes/ls300-rhcp-915-digitalizado.csv` (diagrama da antena);
- bases geográficas do Cerrado em `NEWSim/results/internet-climatica/cerrado/dados/`.

As credenciais do Space-Track vêm do ambiente ou de um `.env` local. `requirements.txt` traz
as versões usadas.

## Resultados

Os principais resultados estão em `dados/simulacao/` (veja o README na raiz).
