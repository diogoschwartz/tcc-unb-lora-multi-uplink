# Relay da campanha de 08 e 09/10/2026

`relay/pluto_relay.c` implementa o relay LoRaWAN com Doppler para Pluto+.
`relay_panel.py` fornece o painel local, `relay_ctl.py` envia comandos UDP e
`doppler_csv.py` carrega e interpola os perfis. `pass_005.csv` é o perfil
pequeno usado pelos testes; `T03_perda_estatica_planejada.csv` define os degraus
do ensaio estático.

## Parâmetros dos ensaios

`relay.conf` traz os valores comuns aos dois dias (SF12, 125 kHz, 868,3 MHz, 1 MS/s, bloco de
512 amostras e fator de escala 8). O que mudou entre os dias:

| Dia | `tx_gain_up` | Doppler | Perda relativa |
|---|---|---|---|
| 08/10 | 0 dB | só na subida | desligada |
| 09/10 | −25 dB | subida e descida | ligada (perfil de cada passagem) |

A configuração completa de cada execução está no `*_configuracoes.json` da pasta correspondente
em `dados/brutos/campanha_hil_2026-10/`. No terminal, o firmware inicia com ADR ligado; nos
ensaios, o ADR foi desligado por telecomando (FPort 10) antes de cada execução, e os quadros
registrados trazem o bit ADR desligado.

## Verificação sem hardware

```sh
cd relay
python3 -B -m unittest test_doppler_csv.py
make selftest
```

## Compilação e controle

A compilação com hardware requer libiio e pthreads. No macOS, o Makefile usa
`$HOME/radioconda`; ajuste `RADIOCONDA` se necessário:

```sh
make RADIOCONDA=/caminho/do/ambiente
```

Para compilar para o Pluto, configure `CROSS` e `PLUTO_LIBS` e use `make arm`.
`build_arm_firmware.sh` requer o runtime e os headers correspondentes ao firmware;
as bibliotecas e os binários pré-compilados não são distribuídos aqui.

Após compilar e instalar o binário no Pluto, `relay_mac.py` controla o equipamento
via SSH. Use `--help` para as opções. A autenticação pode usar `--identity` ou
`PLUTO_PASSWORD`, definida no ambiente. O programa não inclui senha.

O painel busca `iio_info` no PATH; a variável `IIO_INFO` permite informar outro
executável. `check_pluto_iio.sh` aceita `RADIOCONDA_BIN`. O IP USB de exemplo
é `192.168.2.1`; confira as URIs, os canais e os níveis no arquivo `relay.conf`
antes de operar a bancada.
