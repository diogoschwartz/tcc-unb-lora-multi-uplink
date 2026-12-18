# Dados da bancada

O gateway encaminha os pacotes ao ChirpStack. O Node-RED associa os eventos
MQTT de aplicação aos quadros recebidos, registra configurações e ensaios e
alimenta o painel. As funções do painel estão em `3-nodered/experimento/src/`.

`3-nodered/experimento/schema.sql` define as tabelas e visões do experimento. Não há registros medidos nem chaves de dispositivos
nesta distribuição. Para analisar os ensaios, forneça os dados da campanha
à parte e consulte `../../README.md`.
