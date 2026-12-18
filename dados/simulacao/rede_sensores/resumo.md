# Climate Internet LoRa no Cerrado

As órbitas da Rodada 05 foram mantidas. O demonstrador é SSO de 550 km com um satélite e o crescimento é SSO de 500 km com três satélites em três planos, RAAN separados de 60°. O mês de comparação vai de 1 a 31 de janeiro de 2027 UTC, com fim exclusivo. Todos os resultados ambientais se referem à recepção **a bordo**.

## Resultado principal

Na varredura controlada, **p representa a probabilidade pedida de tentar em uma oportunidade geométrica individual**, sem fila. O número de sensores instalados é 3.000. Os números de mensagens e tentativas são médias mensais de três réplicas. O quadro ambiental ocupa 24 B físicos e tem 11 B de aplicação. As linhas abaixo usam crescimento, 915 MHz, SF12/125 nos sensores e nas torres, três canais e captura ligada.

| p por oportunidade | Tentativas ambientais | FAL / rede compartilhado | FAL / rede reservado | Mensagens compartilhado | Mensagens reservado |
| --- | --- | --- | --- | --- | --- |
| 0% | 0 | 86,8% / 84,3% | 75,1% / 69,7% | 0 | 0 |
| 1% | 6 854 | 84,4% / 82,2% | 75,1% / 69,7% | 4 412 | 4 538 |
| 5% | 34 038 | 71,1% / 74,5% | 75,1% / 69,7% | 18 896 | 18 069 |
| 20% | 136 349 | 37,0% / 55,6% | 75,1% / 69,7% | 44 004 | 33 125 |
| 100% | 680 783 | 0,9% / 32,6% | 75,1% / 69,7% | 28 249 | 13 799 |

Comparar cada política com a própria linha de base é essencial. Concentrar o tráfego T0 + D2 das torres num único canal já muda as colisões torre–torre quando p = 0. Em p = 5%, a entrega absoluta da FAL em reservado é 75,1% e a compartilhada é 71,1%. Em p = 20%, o reservado recebe 33 125 mensagens ambientais contra 44 004, protegendo os health checks contra a carga adicional. O modelo mantém oito demoduladores comuns aos canais e assume isolamento entre canais. Nas cargas exercitadas da tabela, a reserva protegeu contra a perda incremental com essa hipótese. Ela continuou sujeita às colisões entre torres.

[Curvas e intervalos](curva-health-check.csv) · [Trade-off de 1, 3 e 5 p.p.](trade-off.csv) · [Perdas por elevação](perdas-elevacao.csv) · [Perdas nas sensibilidades](perdas-sensibilidade-elevacao.csv)

Os intervalos são estimados por bootstrap de 30 dias, 600 reamostragens de blocos, mantendo os pares torre, emissão, receptor alvo e política. Em faixas com menos de cinco dias observados o CSV omite o IC. A tabela de trade-off usa o limite inferior de confiança para testar os orçamentos de 1, 3 e 5 p.p. No compartilhado, a mediana de 18 emissores na janela da FAL em p = 1% resultou em -2,33 p.p. (IC 95% de -3,19 a -1,44 p.p.). Esses orçamentos são ilustrativos. A Rodada 05 não foi interpretada como fonte de um SLA de health check. Há 88 identificações de passagens distintas (órbita, satélite, arco no Cerrado) com tráfego ambiental de ensaio e nenhuma torre ouvida naquele arco.

### Frequências e SF em p = 5%

As torres mantêm SF12 e os instantes de transmissão recuperados da R05. SF10 aparece como opção para o sensor em coexistência. A hipótese principal admite interferência entre SFs no mesmo canal como limite conservador. A sensibilidade também usa SFs ideais isolados no mesmo canal.

| Órbita | MHz | SF sensor | Canal | Health checks FAL (%) | Mensagens ambientais/mês |
| --- | --- | --- | --- | --- | --- |
| crescimento | 915,0 | 12 | compartilhado | 71,1 | 18 896 |
| crescimento | 915,0 | 12 | reservado | 75,1 | 18 069 |
| crescimento | 915,0 | 10 | compartilhado | 82,1 | 8 261 |
| crescimento | 915,0 | 10 | reservado | 75,1 | 8 379 |
| crescimento | 401,5 | 12 | compartilhado | 73,7 | 25 011 |
| crescimento | 401,5 | 12 | reservado | 77,4 | 23 889 |
| crescimento | 401,5 | 10 | compartilhado | 84,8 | 30 756 |
| crescimento | 401,5 | 10 | reservado | 77,4 | 31 172 |
| demonstrador | 915,0 | 12 | compartilhado | 65,8 | 5 523 |
| demonstrador | 915,0 | 12 | reservado | 78,4 | 5 640 |
| demonstrador | 915,0 | 10 | compartilhado | 79,7 | 2 615 |
| demonstrador | 915,0 | 10 | reservado | 78,4 | 2 791 |
| demonstrador | 401,5 | 12 | compartilhado | 71,2 | 8 118 |
| demonstrador | 401,5 | 12 | reservado | 83,8 | 8 229 |
| demonstrador | 401,5 | 10 | compartilhado | 85,1 | 10 066 |
| demonstrador | 401,5 | 10 | reservado | 83,8 | 10 647 |

## Resumo diário calculado no terminal

Para a fila periódica, a fase de geração é uniforme ao longo de 24 h. Cada sensor mantém a medição ou o resumo mais recente e transmite uma vez na primeira oportunidade geométrica aproveitável. Os dados são gerados mesmo quando o satélite não está visível. A medição pontual e o resumo calculado localmente produzem a mesma carga e a mesma distribuição de tráfego se ambos usarem o mesmo tamanho e período. O ensaio varia o conteúdo sem alterar o pacote ou duplicar a simulação. O conteúdo das medições locais não foi sintetizado.

| Órbita | MHz | SF | Canal | Mensagens/dia recebidas | Recebidas/geradas (%) | P95 a bordo (h) | Sensores que entregaram no mês |
| --- | --- | --- | --- | --- | --- | --- | --- |
| crescimento | 915,0 | 10 | compartilhado | 784 | 26,1 | 3,9 | 2 998 |
| crescimento | 915,0 | 10 | reservado | 767 | 25,6 | 3,9 | 2 998 |
| crescimento | 915,0 | 12 | compartilhado | 1 239 | 41,3 | 3,8 | 3 000 |
| crescimento | 915,0 | 12 | reservado | 1 022 | 34,1 | 3,8 | 3 000 |
| crescimento | 401,5 | 10 | compartilhado | 2 487 | 82,9 | 3,8 | 3 000 |
| crescimento | 401,5 | 10 | reservado | 2 426 | 80,9 | 3,8 | 3 000 |
| crescimento | 401,5 | 12 | compartilhado | 1 610 | 53,7 | 3,7 | 3 000 |
| crescimento | 401,5 | 12 | reservado | 1 342 | 44,7 | 3,7 | 3 000 |
| demonstrador | 915,0 | 10 | compartilhado | 611 | 20,4 | 11,2 | 2 996 |
| demonstrador | 915,0 | 10 | reservado | 558 | 18,6 | 11,2 | 2 989 |
| demonstrador | 915,0 | 12 | compartilhado | 443 | 14,8 | 11,1 | 2 942 |
| demonstrador | 915,0 | 12 | reservado | 278 | 9,3 | 11,1 | 2 636 |
| demonstrador | 401,5 | 10 | compartilhado | 1 841 | 61,4 | 11,0 | 3 000 |
| demonstrador | 401,5 | 10 | reservado | 1 679 | 56,0 | 11,0 | 3 000 |
| demonstrador | 401,5 | 12 | compartilhado | 669 | 22,3 | 11,0 | 2 990 |
| demonstrador | 401,5 | 12 | reservado | 446 | 14,9 | 11,0 | 2 876 |

A proposta de quadro de 11 B reserva 2 B para minuto UTC relativo à época, 1 B para sequência, 1 B para tipo e flags e 7 B para os valores. Uma codificação possível é 2 B de temperatura, 2 B de umidade, 2 B de vento e 1 B auxiliar. A posição fixa fica no cadastro. A flag usa os mesmos 11 B com os valores interpretados como estado e variações do evento. Os 13 B adicionais representam a sobrecarga LoRaWAN mínima assumida. A campanha mede a concorrência de rádio e não a execução de firmware ou consumo elétrico.

As tabelas de cenário incluem o denominador de mensagens geradas e o de tentativas, além de mensagens únicas, bytes de aplicação, emissores únicos, distintas que entregaram, recepções por satélite e duplicatas. A sensibilidade usa uma segunda população espacial e 41 torres. Os CSVs por passagem separam sensor visível, transmissor alvo, tentativas no receptor, recepção física e ocupação oferecida por canal. Sensores aptos por geometria no CSV de passagem podem estar sem mensagem pendente. A idade de dados é medida desde a geração até o fim da primeira recepção a bordo.

## Sensibilidade à população

Crescimento, 915 MHz, SF12, três canais e uma réplica por combinação. A carga de referência com p = 0 também está nos CSVs. A atividade aqui se refere à oportunidade, como na primeira tabela.

| Nós instalados | p (%) | Canal | Tentativas no mês | Mensagens a bordo | Health checks FAL (%) |
| --- | --- | --- | --- | --- | --- |
| 200 | 5 | compartilhado | 2 300 | 1 530 | 86,4 |
| 200 | 5 | reservado | 2 300 | 1 586 | 75,1 |
| 200 | 100 | compartilhado | 45 360 | 23 730 | 65,0 |
| 200 | 100 | reservado | 45 360 | 21 995 | 75,1 |
| 20000 | 5 | compartilhado | 226 973 | 46 982 | 20,2 |
| 20000 | 5 | reservado | 226 973 | 30 150 | 75,1 |
| 20000 | 100 | compartilhado | 4 537 477 | 4 823 | 0,0 |
| 20000 | 100 | reservado | 4 537 477 | 2 026 | 75,1 |

## Rajadas regionais correlacionadas

Seis instantes de referência são janelas úteis reais da FAL no demonstrador ao longo do mês, com o mesmo conjunto de eventos para ambas as órbitas. Cada variante gera flags 120 s antes da abertura ou 20 s depois da abertura. Os discos de 50 ou 150 km estão centrados na FAL. O evento dura 600 s e os nós selecionados geram suas flags no instante inicial, como teste de sincronização severa. A atividade local é de 50% ou 100%. O evento é o único tráfego ambiental desse ensaio. As torres continuam com a cadência normal. Flags são válidas por 48 h e tentadas uma vez, sem ACK. A admissão indeferida mantém a flag pendente e a reconsidera em cada oportunidade. Após admissão, o início é sorteado no trecho restante em que cabe o quadro. A tabela usa o crescimento, 915 MHz SF12, 150 km, 100% de ativação e canal reservado, incluindo os dois momentos e duas réplicas.

| Política | q | Flags recebidas (%) | Eventos até 6 h (%) | Até 24 h (%) | Até 48 h (%) | Primeira flag mediana (h) | Flags deferidas | Expiradas sem tentativa |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| abertura | 1,00 | 0,0 | 0,0 | 0,0 | 0,0 | — | 0 | 0 |
| uniforme | 1,00 | 50,0 | 100,0 | 100,0 | 100,0 | 1,64 | 0 | 0 |
| admissao | 0,10 | 53,5 | 100,0 | 100,0 | 100,0 | 1,65 | 2348 | 538 |
| admissao | 0,25 | 64,7 | 100,0 | 100,0 | 100,0 | 1,64 | 1924 | 38 |
| admissao | 0,50 | 61,4 | 100,0 | 100,0 | 100,0 | 1,64 | 1286 | 0 |
| admissao | 1,00 | 50,0 | 100,0 | 100,0 | 100,0 | 1,64 | 0 | 0 |

Os prazos contam eventos, enquanto a primeira coluna percentual conta flags dos nós. Os CSVs incluem tentativas, recebimentos e prazos por evento. O percentual de primeira flag tem amostra pequena e representa os instantes simulados. Os contrastes têm IC de 95% por bootstrap com apenas seis blocos de instantes, o que limita sua interpretação. [Resumo e IC](rajadas-resumo-e-ic.csv) · [Eventos no crescimento](rajada-crescimento-eventos.csv)

## Geometria, receptores e calibração

- Polígono oficial IBGE dos biomas terrestres, 2019, 1:250.000, SIRGAS 2000, convertido para uma projeção azimutal de área equivalente e devolvido a WGS84. A área calculada foi 1 984 554 km². A referência de densidade do estudo usa 1.984.554 km². Foram usadas populações aninhadas de 200, 3.000 e 20.000. As densidades nominal e esparsa são hipóteses. Os 575 km² do WMO-No. 168 são referência para pluviômetros sem registro contínuo em planícies interiores. As resoluções terrestres de GBON contextualizam o espaçamento esparso de 99,6 km. Nenhuma das duas referências valida a capacidade de detectar calor, umidade ou fogo nesta rede. [IBGE](https://geoftp.ibge.gov.br/informacoes_ambientais/estudos_ambientais/biomas/vetores/) · [WMO-No. 168](https://unstats.un.org/unsd/envaccounting/waterGuidelines/Material/WMO_Guide_168_Vol_I_en_hydrological_practices.pdf) · [GBON](https://community.wmo.int/site/knowledge-hub/programmes-and-initiatives/wmo-integrated-global-observing-system-wigos/wmo-global-basic-observing-network-gbon-implementation-and-compliance-monitoring/defining-initial/faqs)
- Foi feita a sobreposição de cada ponto com a cartografia de vegetação BDiA/IBGE 2025. A amostra em área equivalente dá alocação proporcional em expectativa. As contagens efetivas por estrato, população e realização estão no CSV. A classe é pós-estrato e não altera a perda RF do cenário nominal. [Estratos](estratos.csv)
- A lista principal de torres inclui FAL, CHAPADA-1, pan-001, amf-BR-SM3, amf-BR-CST, amf-BR-Sa3, amf-BR-Cui, pan-033, pan-002, pan-003. As demais torres brasileiras do cadastro entram na sensibilidade de 41. Altitude dos sensores a 0 m é hipótese de geometria. Desobstrução, instalação e perdas locais continuam condicionais. O mapa indica o subconjunto de torres usado, com as torres fora do recorte no painel de localização.
- Foram reaproveitados SGP4/WGS72, posições de sítio WGS84, época, planos e fases da R05. A máscara geométrica da campanha é 10°. O rastreio faz amostragem de 30 s e refina as bordas para o relógio de 10 s. Contra o rastreio integral a 10 s, a amostra de 36 combinações nó-satélite reteve 2.723 de 2.724 janelas. A única janela omitida tinha menos de 30 s. [Verificação geométrica](verificacao-geometria.csv) As potências, as fases das colisões e os atrasos de alcance são calculados no tempo de emissão/recepção, com interpolação das efemérides. Uma transmissão pode chegar a mais de um satélite. As tabelas de missão deduplicam pelo ID da emissão.
- O ganho a bordo é 8 dBi e o patch LS300 usa o pior dos dois cortes, com perdas de 3 dB. Torres a 22 dBm e sensores a 19,1 dBm conduzidos são hipóteses de RF. A extensão transpõe a forma do diagrama de antena para 401,5 MHz, mantém os valores de sensibilidade da R05 e testa 6 dB de atenuação adicional nos sensores. O caso a 401,5 MHz é de engenharia e não estabelece disponibilidade de rádios, canais ou autorização para uma rede no bioma. O Catarina documenta a arquitetura de coleta em 401 MHz. O Aldebaran-I especifica 401,5 MHz, SF11 e 250 kHz em sua subida, um precedente com configuração diferente. [Catarina-A1](https://spacelab-ufsc.github.io/catarina-a1-doc/subsystems.html) · [Aldebaran-I, Tabela 1](https://periodicos.unb.br/index.php/ripe/article/download/60259/43716/223342)
- SF12/125 transfere o HIL de 868,1 MHz como hipótese de resposta do receptor. Usa −22,8 dB + margem, referência de −9,4 dB na curva de perda e taxa real em Hz/s. Abaixo de 275 Hz/s, aplica a curva HIL condicional. A partir de 275 Hz/s, usa os bins de taxa com teto de 1/9. O Doppler em 401,5 MHz foi 46,25% do valor a 868,1 MHz para a mesma geometria. SF10 aplica margem e regra Semtech, sem calibração HIL. Há análises com −20 dB + margem e produto dos fatores HIL. Recepção usa reserva de 3 dB e tolerância estática BW/4. A frequência central representa todos os canais simulados de cada faixa no orçamento RF.
- O receptor simula três canais da R05 e oito caminhos de demodulação. Nos ensaios de oito canais, a capacidade continua de oito caminhos. O canal físico no concentrador e a separação espectral reais precisam de verificação. Captura usa potência interferente média no preâmbulo e ao longo do quadro, 6 dB de relação sinal/interferência e aquisição cronológica. Essa é uma aproximação, sensível a preâmbulo, potência e SF. Uma emissão visível contribui para a energia interferente mesmo quando não satisfaz o orçamento de decodificação. O teste dirigido deu diferença de 8,80 dB a favor do sensor a 86° diante da torre a 21°. Com captura ligada, o sensor passou e a torre perdeu o preâmbulo ou o quadro. O teste invertido deu 14,60 dB a favor da torre. [Caso dirigido](captura-dirigida.csv)
- Na política de reserva, as torres usam o canal zero e os sensores usam os restantes. A comparação preserva o mesmo tempo de rádio disponível e modela os demoduladores em comum. O cenário de sensibilidade com SFs isolados aproxima o limite ideal. A interferência entre canais permanece sem parâmetros medidos.

## Verificações, cobertura dos ensaios e pendências

Foi reproduzida exatamente a fila de recepção da R05 para 41 torres e T1 D2. Demonstrador: 10627 de 23145 quadros. Crescimento: 20826 de 32367. O p = 0 da extensão reporta separadamente health checks T0, com potência variável, alcance em múltiplos receptores, aquisição por preâmbulo e linha de base própria de cada política. Por isso o denominador e o resultado são diferentes. A triagem anterior bateu numericamente, e o benchmark ALOHA com 100 réplicas em 300 s confirmou a ordem de grandeza de **85 tentativas em SF12 e 341 em SF10** para cerca de 90% sem colisão em oito canais. A conferência de 550 km e 20° deu 1.125 km de raio, 3,96 milhões de km² e 5,37 min de passagem zenital. [Baseline](validacao-linha-base.csv) · [ALOHA](validacao-aloha.csv)

Rodaram 240 cenários de carga controlada, incluindo p de 0 a 100%, 24 cenários de estresse/esparso, 64 cenários de resumo diário, 96 sensibilidades de receptor/propagação e 1.536 cenários de rajada, contando as duas opções de partilha de canal. A capacidade obtida depende da carga e da geometria observada de cada passagem. O ensaio de rajada preservou os sorteios de ativação por réplica, momento e região ao comparar políticas. Os testes de sensibilidade de estresse usam uma única réplica por combinação observada e ficam sem IC próprio. A comparação de canal reservado não implica capacidade de recepção sem interferência real fora do canal. A extensão priorizou LoRa CSS no Cerrado. Amazônia, LR-FHSS, MAC segmentado e o enlace de descarga à central ficam para uma extensão posterior. Falta calibração em campo da vegetação, antena, ruído local, interferência entre os SFs e entre canais utilizados no equipamento real.

[Configuração](config.json) · [Manifesto](manifesto.json) · [Cenários do crescimento](principal-crescimento-cenarios.csv) · [Passagens do crescimento](principal-crescimento-passagens.csv)
