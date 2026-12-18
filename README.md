# Arquitetura multi-uplink com LoRa direto ao satélite — códigos e dados do TCC

Códigos e dados do Trabalho de Conclusão de Curso de Diogo Godinho Schwartz
(Engenharia Elétrica, UnB, 2026): proposta de uma arquitetura multi-uplink para uma
torre de monitoramento ambiental no Cerrado e avaliação em bancada HIL do LoRa direto
ao satélite sob o Doppler de passagens em órbita baixa.

## Do dado bruto ao texto

1. **Passagens orbitais.** `codigo/orbitas/` calcula, a partir dos TLEs do AlfaCrux, o
   Doppler e a perda de percurso de cada passagem sobre a UnB. Os perfis das 44 passagens
   estão em `dados/brutos/campanha_hil_2026-10/alphacrux_channel_results/`.
2. **Bancada.** O terminal E77 (`codigo/firmware/`) transmite; o relay do Pluto+
   (`codigo/relay_campanha/`) aplica o perfil; o gateway WM1302, o ChirpStack e o Node-RED
   (`codigo/infra_bancada/`) registram a recepção. Na campanha, o relay foi operado pelo
   painel web `codigo/relay_campanha/relay/relay_panel.py`, rodando no computador, e a
   recepção foi acompanhada no painel do Node-RED (página `Experimento`).
3. **Registros da campanha.** `dados/brutos/campanha_hil_2026-10/` tem, para cada execução
   de 08/10 (`DIA 2/`) e 09/10 (`Dia03_*`), o registro do Pluto+ (`*_pluto.csv`, `*_pacotes.csv`),
   a exportação do Node-RED (`doppler_teste_*.csv`) e a configuração do ensaio.
4. **Associação e recorte.** `codigo/analise_campanha/` associa cada tentativa à recepção
   (`analysis_outputs/master_packets.csv`); `analyze_static_power_steps.py` agrupa os degraus de
   perda do ensaio T03. `codigo/ferramentas/recorte_gravacao_valida.py`
   separa a gravação válida de cada passagem (`dados/processados/fases_quadros_campanha.csv` e
   `gravacoes_validas_resumo.csv`); o critério está em `dados/RECORTE_GRAVACAO_VALIDA.md`.
5. **Números da campanha.** Em `codigo/ferramentas/`:
   - `isolamento.py`: ensaio de isolamento (`dados/processados/isolamento.csv`);
   - `validacao_bancada.py`: concordância do RSSIS e do Doppler (`validacao_bancada_concordancia.csv`);
   - `pdr_perda_relativa.py`: PDR por faixa de taxa de Doppler e curvas que alimentam a simulação
     (`dados/processados/simulacao_bancada/`);
   - `pdr_snr_equivalente.py`: comparação com SNR equivalente;
   - `fracao_alta_taxa.py` e `calculos_dados_enlaces.py`: fração do contato acima do limite,
     tempo no ar e capacidade do enlace.
6. **Simulação.** `codigo/simulacao/` contém o simulador. Os principais resultados estão em
   `dados/simulacao/`:
   - `rodada05-arquiteturas.csv`: passagens por dia, hiatos e capacidade de cada configuração;
   - `rodada05-opcoes-resumo.csv` e `rodada05-estacoes-subconjuntos.csv`: configurações
     principais e latência por rede de estações;
   - `passagens_orbitais.csv`: passagens calculadas do AlfaCrux, do demonstrador e do crescimento;
   - `rede_sensores/` e `coordenacao/`: sensores sem coordenação e acesso coordenado.

   As órbitas do Perceive são sintéticas; os TLEs estão em `codigo/florasat_orbitas/`, usados
   nas visualizações e nos vídeos feitos no FLoRaSat.

## Uso

Use Python 3.12. As dependências estão em `requirements-analise.txt` e, para o simulador, em
`codigo/simulacao/requirements.txt`. Rode os scripts na raiz do repositório. Por exemplo:

```sh
python3 codigo/analise_campanha/full_scientific_analysis.py
python3 codigo/analise_campanha/analyze_static_power_steps.py
python3 codigo/ferramentas/recorte_gravacao_valida.py
python3 codigo/ferramentas/isolamento.py
python3 codigo/ferramentas/validacao_bancada.py
python3 codigo/ferramentas/pdr_perda_relativa.py
python3 codigo/ferramentas/pdr_snr_equivalente.py
```

O relay tem testes sem hardware:

```sh
cd codigo/relay_campanha/relay
python3 -B -m unittest test_doppler_csv.py
make selftest
```

## Limites

- O firmware é parcial: faltam inicialização, HAL/CMSIS e parte do middleware
  (veja `codigo/firmware/LEIA-ME.md`). O duty cycle foi desligado para os ensaios em bancada;
  para operação real, compile com `-DEXPERIMENT_DUTY_CYCLE_ENABLED=1`.
- O simulador precisa de entradas não distribuídas (veja `codigo/simulacao/LEIA-ME.md`).
- Os dados da torre da FAL e a planilha de orçamento da unidade não são distribuídos.
- DevEUI, DevAddr, Gateway ID e o nome do dispositivo foram trocados por valores de exemplo
  (`0000000000000001`, `00000001`, `0102030405060708`, `E77 terminal`) no código e nos dados.
  As senhas do Postgres e o segredo da API do ChirpStack devem ser definidos no ambiente
  (veja `codigo/infra_bancada/README.md`).
