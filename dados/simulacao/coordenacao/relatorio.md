# Coordenação v2 — torres prioritárias e sensores a bateria

## Conclusão

1. A proteção selecionada pelo piloto foi **PT**. Os resultados distinguem colisão, propagação e falta de vaga.
2. Com **100 sensores**, o melhor arranjo pelo total entregue/dia, com zero colisões observadas nas torres, foi **S3 + PT**, com **530 mensagens/dia** na população e entrega FAL de **93,4%**.
3. Com **3.000 sensores**, esse critério selecionou **S3 + PT**, com **2 791 mensagens/dia** e FAL de **93,4%**.
4. Os sensores das duas opções acima gastaram, respectivamente, **0,00 s/dia** e **0,00 s/dia** em escuta simulada. Aquisição GNSS e consumo elétrico do nó estão fora dessa métrica.
5. Os resultados de alertas e da expansão para 41 e 57 locais estão nas tabelas abaixo. O destino simulado é a recepção a bordo.

## Controles, órbitas e hipóteses

- Crescimento SSO500_N3P3_R60 e demonstrador SSO550_N1P1, mesmo mês de janeiro de 2027, fim exclusivo, SGP4 e máscara individual de 10°. Sensores aninhados de 100, 200, 1.000 e 3.000. FAL mais nove pontos do cadastro no caso principal.
- A validação com a curva recalculada usou 11 B com resumo diário, recebendo **37.292 e 37.069** mensagens nas réplicas 0 e 1. R0 resultou em **86,8% na FAL e 84,3% na rede**. O FSPL de validação a 550 km e 923,3 MHz foi **146,562 dB**. [Validação](validacao-base.csv)
- A v2 gera um dado no instante da vaga. Com aviso, a geração depende de escuta bem-sucedida. Os modelos sem aviso usam a agenda ou probabilidades de geração por oportunidade. A validação arquivada permanece à parte. Comparando a carga de S2, o p igualado foi **9,769%** na população de 3.000. Há também contraste com p = 5%.
- A subida principal usa SF12/125 a 915 MHz, com 7 B de aplicação na rotina e 11 B na flag. Em 11 B de rotina há uma sensibilidade. Sensores a 19,1 dBm, torres a 22 dBm e antena patch do LS300 no pior corte. O receptor do Cerrado fornece a captura de 6 dB e oito caminhos de demodulação. A banda regulatória e a resposta transferida da bancada de 868,1 MHz são hipóteses de projeto.
- O aviso físico usa descida de 923,3 MHz, SF12/500, EIRP de 29,2 dBm como hipótese, patch, 3 dB de perdas de implementação/polarização e 3 dB de reserva. As sensibilidades de −132 e −134 dBm vêm do LR1120, pp. 20–21. O corte é por margem calculada e elevação, sem curva probabilística de erro do beacon. As três cópias podem falhar juntas no mesmo trecho do enlace. [Datasheet local](../../../Perceive-Rodada05/fontes/datasheets/Semtech2025-LR1120-datasheet.pdf)
- Relógio de 0, 20 ou 50 ppm, distribuição uniforme do erro assinado entre os limites e guarda de 20 ms para propagação, hipótese. No caso com aviso o tempo é reacertado na sessão. Para S3, assume-se sincronização GNSS horária e erro de borda de visibilidade crescendo até 5 s por dia desde a atualização orbital semanal. Essas hipóteses não medem o custo de um fix GNSS. Transmissões que não cabem na guarda são bloqueadas antes de ocupar a vaga.

### Piloto e vegetação

Piloto de 100 pontos do cadastro: antrópica dominante: 47, savana: 30, savana aberta: 14, florestal: 5, outra classe cartografada: 3, aberta natural: 1. Variante de 100 em vegetação nativa: savana: 64, savana aberta: 26, florestal: 10. A classificação é geográfica. Os ensaios usam o mesmo orçamento de rádio e não imputam atenuação por classe de vegetação.

## Torres e disponibilidade de vagas

| Sensores | Proteção | FAL (%) | Rede (%) | Quadros de torre com colisão observada | Δ FAL vs só torres (p.p.) | Quadros sem vaga |
| --- | --- | --- | --- | --- | --- | --- |
| 100 | PF | 91,4 | 93,9 | 0 | 0,00 | 0 |
| 100 | PT | 93,4 | 94,6 | 0 | 0,00 | 5 |
| 100 | PTF | 92,6 | 92,1 | 0 | 0,00 | 267 |
| 200 | PF | 91,4 | 93,9 | 0 | 0,00 | 0 |
| 200 | PT | 93,4 | 94,6 | 0 | 0,00 | 5 |
| 200 | PTF | 92,6 | 92,1 | 0 | 0,00 | 267 |
| 1000 | PF | 91,4 | 93,9 | 0 | 0,00 | 0 |
| 1000 | PT | 93,4 | 94,6 | 0 | 0,00 | 5 |
| 1000 | PTF | 92,6 | 92,1 | 0 | 0,00 | 267 |
| 3000 | PF | 91,4 | 93,9 | 0 | 0,00 | 0 |
| 3000 | PT | 93,4 | 94,6 | 0 | 0,00 | 5 |
| 3000 | PTF | 92,6 | 92,1 | 0 | 0,00 | 267 |

A comparação relativa usa o controle sem sensores de **cada proteção**, porque o orçamento de vagas muda. O intervalo de confiança é por bootstrap de 30 dias, 500 reamostragens, pareando os quadros originalmente planejados. As três réplicas usam a mesma referência determinística das torres e sementes distintas para os sensores. Em `torres-perdas.csv`, a colisão observada em um receptor é contabilizada ainda que haja recepção em outro. As parcelas de falha do quadro na missão são exclusivas, selecionando a etapa mais avançada atingida entre os receptores. Perdas de guarda e falta de vaga são registradas fora das causas RF. P-F pressupõe isolamento entre canais. As vagas são serializadas por rádio de cada torre. [Perdas e ICs](torres-perdas.csv)

## Agendamento dos sensores

Agrupamento espacial por bisseção em área equivalente, com grupos equilibrados pelo número de vagas e máscara calculada no próprio sensor. A agenda testa todos os minutos em que há oportunidade. Cada satélite convoca um grupo por minuto e grupos que acabaram de ser chamados aguardam 15 min antes de disputar nova vaga, hipótese para evitar chamadas repetidas no mesmo contato. Essa regra pode omitir um segundo encontro muito próximo. A agenda usa também a contagem prevista de sensores com margem para ouvir o beacon e pode adiar a chamada em um minuto para aproveitar uma melhoria de sinal. A seleção avalia a margem individual a 923,3 MHz na cópia intermediária do aviso, e a recepção é depois definida nas três cópias. A variante de sensibilidade do rádio mantém essa mesma regra de agenda. Grupos que não cabem no orçamento podem ficar sem chamada. Para 3.000 nós, no caso S2, foram **135,1 min-sat/dia** visíveis e **44,4 min-sat/dia** sem sessão. Média de **24,40** e pico de **48** tentativas por sessão, capacidade de **48** na rotina. Em **15212** oportunidades de grupo e satélite, **12493** ficaram sem chamada. [Aproveitamento](aproveitamento.csv)

| População | Política | FAL (%) | Colisões | Recebidas/chamadas (%) | Intervalo P95 (h) | Sensor-janelas 24 h com entrega (%) | Escuta (s/dia) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 100 | R2 | 83,7 | 977 | 64,2 | 36,1 | 87,2 | 0,00 |
| 100 | S0 | 93,4 | 0 | 64,7 | 36,0 | 87,4 | 0,00 |
| 100 | S1 | 93,4 | 0 | 25,3 | 65,7 | 65,2 | 166,70 |
| 100 | S2 | 93,4 | 0 | 36,5 | 21,6 | 68,1 | 166,70 |
| 100 | S3 | 93,4 | 0 | 81,2 | 8,6 | 100,0 | 0,00 |
| 1000 | R2 | 64,7 | 1 941 | 52,6 | 76,3 | 60,1 | 0,00 |
| 1000 | S0 | 93,4 | 0 | 46,8 | 86,0 | 55,6 | 0,00 |
| 1000 | S1 | 93,4 | 0 | 24,7 | 119,9 | 46,7 | 112,74 |
| 1000 | S2 | 93,4 | 0 | 53,0 | 53,6 | 67,6 | 112,74 |
| 1000 | S3 | 93,4 | 0 | 82,2 | 23,7 | 91,4 | 0,00 |
| 200 | R2 | 79,6 | 1 197 | 61,9 | 37,6 | 86,0 | 0,00 |
| 200 | S0 | 93,4 | 0 | 61,2 | 38,2 | 85,4 | 0,00 |
| 200 | S1 | 93,4 | 0 | 23,4 | 82,6 | 63,4 | 159,59 |
| 200 | S2 | 93,4 | 0 | 38,4 | 22,6 | 69,0 | 159,59 |
| 200 | S3 | 93,4 | 0 | 80,5 | 8,8 | 100,0 | 0,00 |
| 3000 | R2 | 59,7 | 2 238 | 48,6 | 175,2 | 30,9 | 0,00 |
| 3000 | S0 | 93,4 | 0 | 40,9 | 203,9 | 26,6 | 0,00 |
| 3000 | S1 | 93,4 | 0 | 25,7 | 162,8 | 23,3 | 76,83 |
| 3000 | S2 | 93,4 | 0 | 59,7 | 85,7 | 40,5 | 76,83 |
| 3000 | S3 | 93,4 | 0 | 81,1 | 56,0 | 51,9 | 0,00 |

Para S0/R2 o denominador da coluna de entrega é a geração aleatória. Para S3, a chamada é uma vaga prevista pela agenda. Para S1/S2 é o número de vagas candidatas individuais levantadas pela agenda, incluindo falhas de recepção do aviso. Intervalos usam as entregas consecutivas de cada nó. As janelas de 6, 12 e 24 h são blocos fixos em UTC e o denominador inclui todos os sensores e todos os blocos. A tabela não imputa latência inexistente a sensores sem duas entregas. [Intervalos individuais](sensores-intervalos.csv) · [Resumo](resumo.csv)

### Recuperação do aviso no cenário de 3.000

| Regra | Episódios | Censurados | Recuperação P50 (h) | Recuperação P95 (h) | Escuta de recuperação (s/dia) |
| --- | --- | --- | --- | --- | --- |
| A | 40667 | 2657 | 11,8 | 112,0 | 32,35 |
| B | 34473 | 2672 | 18,9 | 140,4 | 67,84 |
| C | 45543 | 2646 | 11,8 | 67,8 | 572,77 |

O aviso carrega os dois próximos horários de chamada. Nesta implementação, o rastreio de recuperação é avaliado nas próximas sessões atribuídas ao grupo. Rec-A usa o segundo horário guardado após a primeira perda e passa a usar Rec-B quando erra também o segundo horário. Rec-B cobra 30 s por passagem prevista durante a recuperação. Uma diferença de previsão maior que 9 s impede a recepção nessa janela de 30 s na aproximação usada. Rec-C cobra a escuta de toda a janela geométrica no período de recuperação. O estado volta ao normal em uma sessão útil do grupo. Essa é uma simulação de oportunidades, ainda sem fase de aquisição em bancada. [Episódios](recuperacao.csv) · [Avisos previstos](avisos.csv)

## Rajadas

Seis instantes durante a janela original da FAL, com geração de flags por todos os sensores dentro de 150 km. Rotina e flags compartilham as mesmas sessões temporais, com 3 ou 6 vagas de disputa para as flags. Para manter o mesmo modelo de airtime no teste misto, a rotina nesse contraste também usa 11 B. As flags têm uma tentativa dentro de 48 h. O evento pode disparar escuta do nó no teste sintético.

| Política | Vagas de disputa | Eventos incluindo réplicas | Até 1 h (%) | Até 6 h (%) | Até 24 h (%) | Primeira flag mediana (h) |
| --- | --- | --- | --- | --- | --- | --- |
| S1 | 3 | 18 | 16,7 | 33,3 | 44,4 | 1,19 |
| S1 | 6 | 18 | 16,7 | 38,9 | 61,1 | 1,19 |
| S2 | 3 | 18 | 16,7 | 33,3 | 44,4 | 1,19 |
| S2 | 6 | 18 | 16,7 | 38,9 | 61,1 | 1,19 |

[Resultados por evento](rajadas.csv)

## Contraste a 401,5 MHz

Em 401,5 MHz, sensores SF10, subida de torre SF12 e mesma hipótese de aviso. O quadro fica marcado como **sem calibração HIL**.

| Política | Sensores recebidos/dia | FAL (%) | Recebidas/chamadas (%) |
| --- | --- | --- | --- |
| S1 | 955 | 94,6 | 27,7 |
| S2 | 2 217 | 94,6 | 64,4 |
| S3 | 3 308 | 94,6 | 96,1 |

LR-FHSS para a mesma rajada ficou pendente. Os scripts reaproveitados têm referência de airtime e de margem da Rodada 05. A avaliação de rajada depende de um receptor LR-FHSS com modelo de fragmentos, saltos e colisão próprio. Usar a captura de CSS produziria uma comparação sem base.

## Rede ampliada e chamadas por torre

| Torres | Alocação | FAL (%) | Rede (%) | Quadros sem vaga | Espera P95 dos atendidos (s) | Mensagens de sensor/dia |
| --- | --- | --- | --- | --- | --- | --- |
| 41 | fixa | 68,5 | 67,8 | 16 965 | 85 549,6 | 2 056 |
| 41 | convocada | 94,6 | 93,2 | 2 | 11 250,6 | 2 056 |
| 57 | fixa | 64,2 | 65,4 | 29 612 | 85 553,9 | 2 056 |
| 57 | convocada | 93,8 | 93,3 | 8 | 11 391,3 | 2 056 |

As 41 torres são os pontos brasileiros, e 57 inclui o catálogo completo. Todos concorrem com os mesmos 3.000 sensores. A vaga fixa recircula os IDs de torre pelo relógio. A chamada decide entre torres com quadros pendentes na janela conhecida, priorizando a FAL e depois o quadro mais antigo. O teste supõe conhecimento da fila a bordo ou por agenda comum. O aviso de concessão acrescenta três bytes por vaga, com tamanho testado contra o intervalo entre repetições. A hipótese de recepção das concessões pelas torres ainda é ideal. A fila conserva os quadros para a próxima janela útil da torre por até 24 h, hipótese. A saída por torre registra os quadros enviados fora da janela original e os que ficaram sem vaga até expirar ou atingir o fim da campanha. A descoberta de pendências sem informação prévia permanece aberta. [Métricas por torre](escala-torres.csv) · [Concessões](concessoes-torres.csv)

| Torres | Alocação | Pico da demanda | Minutos com demanda superior às vagas | Minutos com pendência e vaga ociosa |
| --- | --- | --- | --- | --- |
| 41 | convocada | 101 | 1925 | 351 |
| 41 | fixa | 1021 | 4981 | 4944 |
| 57 | convocada | 119 | 2727 | 523 |
| 57 | fixa | 1107 | 6516 | 6486 |

Cada linha de demanda resume o pico de quadros aguardando e já atendidos no mesmo minuto, com visibilidade útil. A disponibilidade de vagas vale por minuto somando três canais. O instante de maior demanda pode variar por estratégia porque a fila altera os minutos seguintes. [Demanda por minuto](janelas-escala.csv)

### Sensibilidade ao aviso nas torres

A matriz principal usa autorização ideal nas torres para isolar o efeito de colisões. O cenário a seguir exige que a torre possa receber ao menos um dos três avisos físicos comuns da sessão, com o orçamento do LR1120 também aplicado à torre por hipótese. A disponibilidade do aviso e a espera até uma vaga passam a restringir a entrega. As perdas desse filtro aparecem como ausência de vaga autorizada, em conjunto com falta de espaço.

| Torres | Sensores | Sens. beacon (dBm) | Alocação | FAL (%) | Rede (%) | Quadros sem vaga autorizada | Colisões |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 10 | 100 | -134 | prioridade | 71,2 | 70,1 | 1 715 | 0 |
| 10 | 100 | -132 | prioridade | 61,1 | 60,1 | 2 611 | 0 |
| 10 | 3000 | -134 | prioridade | 71,2 | 70,1 | 1 715 | 0 |
| 10 | 3000 | -132 | prioridade | 61,1 | 60,1 | 2 611 | 0 |
| 41 | 3000 | -134 | convocada | 93,4 | 87,3 | 2 393 | 0 |
| 41 | 3000 | -134 | fixa | 49,4 | 50,2 | 24 420 | 0 |
| 41 | 3000 | -132 | convocada | 90,3 | 74,1 | 6 924 | 0 |
| 41 | 3000 | -132 | fixa | 40,1 | 40,1 | 26 948 | 0 |
| 57 | 3000 | -134 | convocada | 94,2 | 88,5 | 2 632 | 0 |
| 57 | 3000 | -134 | fixa | 45,9 | 46,7 | 36 967 | 0 |
| 57 | 3000 | -132 | convocada | 92,2 | 78,2 | 7 395 | 0 |
| 57 | 3000 | -132 | fixa | 31,1 | 33,4 | 39 575 | 0 |

## Reprodução

Use o ambiente da campanha do Cerrado. Rode `python validar_base.py`, `python executar.py protecao`, `python executar.py matriz --protecao PT`, `python executar.py escala --protecao PT`, `python executar.py controle --protecao PT` e `python relatorio.py`. A configuração e o manifesto identificam os insumos arquivados e os produtos gerados. Nenhuma etapa regrava campanhas anteriores.
