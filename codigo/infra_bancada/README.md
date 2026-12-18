# Infraestrutura da bancada

| Pasta | Conteúdo |
|---|---|
| `1-gateway-wm1302/` | Configuração, serviço e patch do packet forwarder |
| `2-chirpstack-docker/` | Docker Compose e configurações do ChirpStack |
| `3-nodered/` | Fluxos do Node-RED e fontes do painel usado na campanha |

O relay do Pluto+ e o painel que o controla estão em `../relay_campanha/`.

## ChirpStack

Na pasta `2-chirpstack-docker/`, copie `.env.example` para `.env` e preencha
`POSTGRES_PASSWORD` e `CHIRPSTACK_API_SECRET`. Para o segredo da API, pode ser
usado `openssl rand -hex 32`. Use uma senha alfanumérica/hexadecimal no Postgres
ou faça o escape dos caracteres reservados no DSN. O Compose recusa valores vazios.
As variáveis são repassadas ao container do ChirpStack e lidas pelo TOML.

```sh
cd 2-chirpstack-docker
cp .env.example .env
# Preencha o arquivo .env antes do próximo comando.
docker compose up -d
```

A senha inicial do banco só é aplicada quando o volume do Postgres é criado.
O Compose mantém as imagens e a topologia do material original; não foi feito
um ensaio de implantação nesta revisão.

## Node-RED e gateway

O Node-RED recebe os uplinks do ChirpStack (MQTT) e os quadros do packet forwarder,
decodifica a carga do E77, grava tudo no PostgreSQL e serve o painel (Dashboard 2.0).
`flows.json` traz a página `Experimento`, o painel usado na campanha: configurar o
transmissor por telecomandos, acompanhar a recepção ao vivo, registrar os testes e
exportar os CSVs. Importe-o no Node-RED com o Dashboard 2.0 instalado. As funções e os
modelos da página estão em `experimento/src/`; `experimento/build_flow.py` monta a página
a partir deles e a publica pela Admin API local do Node-RED.

Os identificadores de exemplo são:

- DevEUI: `0000000000000001`;
- Gateway ID: `0102030405060708`;
- Application ID: `00000000-0000-0000-0000-000000000001`.

Configure seus próprios identificadores em `experimento/src/fn_init.js` e nos
fluxos importados. Defina `POSTGRES_USER` e `POSTGRES_PASSWORD` no ambiente do
processo Node-RED; os nós PostgreSQL e o gerador de fluxo usam essas variáveis.
O `.env` do Compose não é carregado automaticamente pelo Node-RED.

Os caminhos `/opt/tcc/...` são exemplos para instalação. Ajuste-os
nos serviços, nos fluxos e nos fontes de manutenção para sua instalação.
O patch do WM1302 deve ser aplicado ao commit indicado em
`1-gateway-wm1302/sx1302_hal_commit_base.txt`.

O esquema SQL do banco `doppler_study` está em `3-nodered/experimento/schema.sql`.
O dump de dados, as credenciais do Node-RED e o banco do ChirpStack não são
incluídos. Cadastre os dispositivos e suas chaves na sua própria instalação.
