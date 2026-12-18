# Gravações válidas das passagens emuladas (campanha HIL, 08 e 09/10/2026)

O recorte é feito por `codigo/ferramentas/recorte_gravacao_valida.py`, que grava `dados/processados/fases_quadros_campanha.csv` (fase de cada quadro) e `dados/processados/gravacoes_validas_resumo.csv` (resumo abaixo).

## Critério

| Fase | Como foi identificada | Tratamento |
|---|---|---|
| antes do play | 09/10: tempo do perfil igual a 0. 08/10 (registro sem tempo do perfil): quadros anteriores ao primeiro Doppler não nulo | excluída |
| abortada | quadros com perfil anteriores ao último reinício da execução (o tempo do perfil volta a diminuir) | excluída |
| depois do fim | tempo do perfil igual ou maior que a duração do perfil (inclui o salto do Doppler para zero no último instante) | excluída |
| gravação válida | demais quadros | única fase usada nas análises por passagem |

Também ficam fora quatro recepções do *gateway* sem tentativa correspondente no Pluto+ (execuções 19 de 08/10, 5 com salto, 19-2 e 30 com salto, de 09/10). Cada uma é a última linha da exportação do *gateway*, recebida depois que o registro do Pluto+ já tinha sido exportado.

## Totais

| Fase | Tentativas | Recebidas |
|---|---|---|
| antes do play | 42 | 34 |
| abortada | 4 | 0 |
| depois do fim | 14 | 12 |
| gravação válida | 545 | 494 |
| total | 605 | 540 |

Os totais por execução estão em `dados/processados/gravacoes_validas_resumo.csv`. O tempo do perfil de 08/10 não foi registrado pelo Pluto+; vem da associação em `master_packets.csv`.
