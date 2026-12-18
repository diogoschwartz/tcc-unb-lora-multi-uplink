# Órbitas das configurações simuladas, para as visualizações e os vídeos no FLoRaSat

TLEs gerados a partir dos mesmos elementos que o simulador Python da Rodada 05 usa
(`results/rodada04/scripts/modelo.py`, função `make`; `simulator/orbita.py`, `satellite`):
órbita circular (e = 0, argumento do perigeu 0), modelo WGS72, época 2027-01-01 00:00 UTC,
inclinação heliossíncrona calculada por `physical_sso` (500 km: 97,402°; 550 km: 97,593°),
RAAN = j × separação, anomalia média = 360° × k / (satélites no plano).

| Arquivo | Painel da figura de cobertura (Seção 4.3.1) | Satélites | Planos (RAAN) | Fases (anomalia média) |
|---|---|---|---|---|
| SSO550_N1P1.tle | (a) demonstrador | 1 a 550 km | 0° | 0° |
| SSO500_N3P2_R90.tle | (b) | 3 a 500 km | 0° (2 sat.) e 90° (1 sat.) | 0°/180° e 0° |
| SSO500_N3P3_R60.tle | (c) crescimento | 3 a 500 km | 0°, 60° e 120° | 0° em cada |
| SSO500_N6P2_R90.tle | (d) | 6 a 500 km | 0° e 90° | 0°/120°/240° em cada |

Os números NORAD (90001–90013) são fictícios. `elementos_resumo.csv` lista os elementos.
Para reproduzir a mesma geometria, iniciar a simulação do FLoRaSat em 2027-01-01 00:00 UTC.
