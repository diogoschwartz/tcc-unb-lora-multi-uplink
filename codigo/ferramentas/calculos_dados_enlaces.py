#!/usr/bin/env python3
"""Tipos e quantidade de dados da torre da FAL e capacidade dos enlaces (objetivos 1 e 5).

Lê (somente leitura):
  dados/brutos/torre_fal/Dados_Torre/raw/*.dat  (TOB1 do CR1000X; cabeçalho e tamanhos)
  dados/brutos/campanha_hil_2026-10/alphacrux_channel_results/channel_passes_summary.csv
Escreve dados/processados/dados_enlaces_resumo.txt.

Premissas explícitas (todas no texto de saída):
  - cadências observadas nos brutos: Meteo e Fluxo 1 registro/30 min no arquivo; solo 1/10 min;
    Fluxo grava a 10 Hz no datalogger (contador RECORD), cenário alternativo;
  - LoRa: SF12/125 kHz/CR 4/5, LDRO, cabeçalho explícito, CRC, preâmbulo 8 (fórmula SX127x);
    carga máxima de aplicação em DR0 no EU868 = 51 B (RP002-1.0.4, Tab. 12, p. 33);
    sobrecarga LoRaWAN de 13 B (MHDR 1 + FHDR 7 + FPort 1 + MIC 4), sem FOpts;
    ciclo de trabalho 1 % por hora na sub-faixa 868,0–868,6 MHz (ECC Report 357, p. 11);
    PDR de 90,6 % (campanha HIL, gravações válidas das passagens) como fator de desconto;
  - janelas: AlfaCrux, 44 passagens em 15 dias (perfis da campanha) e Perceive SSO,
    4 passagens/dia de 10,4 min (Moreira et al., 2025, Tab. 3, p. 5).
Os registros da torre não são distribuídos; sem eles, a primeira parte é omitida e as demais são calculadas.
Uso (raiz do repositório): python3 codigo/ferramentas/calculos_dados_enlaces.py
"""
import csv, glob, math, os
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
RAW = RAIZ / "dados" / "brutos" / "torre_fal" / "Dados_Torre" / "raw"
PASS = RAIZ / "dados" / "brutos" / "campanha_hil_2026-10" / "alphacrux_channel_results" / "channel_passes_summary.csv"
SAI = RAIZ / "dados" / "processados" / "dados_enlaces_resumo.txt"
TAM = {"ULONG": 4, "IEEE4": 4, "LONG": 4, "IEEE8": 8, "UINT2": 2, "INT2": 2, "FP2": 2, "BOOL": 1}
L = []; p = L.append


def cabecalho(path):
    raw = open(path, "rb").read()
    linhas, i = [], 0
    for _ in range(5):
        j = raw.index(b"\r\n", i); linhas.append(raw[i:j].decode("utf-8", "replace")); i = j + 2
    campos = [[c.strip('"') for c in l.split(",")] for l in linhas]
    return campos, i, len(raw)


def toa_s(pl_phy, sf=12, bw=125e3, cr=1, npre=8, crc=1, ih=0, de=1):
    ts = 2 ** sf / bw
    n = 8 + max(math.ceil((8 * pl_phy - 4 * sf + 28 + 16 * crc - 20 * ih) / (4 * (sf - 2 * de))) * (cr + 4), 0)
    return (npre + 4.25 + n) * ts


cad = {"Meteo": 1800, "Fluxo": 1800, "solo": 600}
regs_arq = {"Meteo": 1, "Fluxo": 1, "solo": 3}
if sorted(glob.glob(str(RAW / "*TABLE0_2026*.dat"))):
    p("== Tabelas do datalogger (CR1000X, programa FAL_UnB_MAR2026.CR1X) ==")
    tot_util = tot_transf = 0
    for tab, idx in (("Meteo", 0), ("Fluxo", 2), ("solo", 4)):
        f = sorted(glob.glob(str(RAW / f"*TABLE{idx}_2026*.dat")))[0]
        (meta, nomes, unid, proc, tipos), hdr, _ = cabecalho(f)
        rec = sum(TAM[t] for t in tipos)
        var = [f"{n} [{u or '-'}; {pr}]" for n, u, pr in zip(nomes[3:], unid[3:], proc[3:])]
        por_dia = 86400 // cad[tab]
        util = por_dia * rec
        arqs_dia = por_dia // regs_arq[tab]
        transf = arqs_dia * hdr + util
        tot_util += util; tot_transf += transf
        p(f"{tab}: {len(nomes)-3} variáveis, todas IEEE4 (4 B) + carimbo e RECORD (3 × 4 B) → registro de {rec} B")
        p(f"   variáveis: {', '.join(var)}")
        p(f"   cadência {cad[tab]//60} min → {por_dia} registros/dia = {util} B/dia de dados; "
          f"{arqs_dia} arquivos/dia com cabeçalho de {hdr} B → {transf} B/dia transferidos")
    p(f"TOTAL atual: {tot_util} B/dia de dados ({tot_util/1024:.1f} KiB), {tot_transf} B/dia transferidos ({tot_transf/1024:.1f} KiB); "
      f"cabeçalhos = {100*(1-tot_util/tot_transf):.0f} % do volume")
    flux10 = 10 * 86400 * 32
    p(f"Cenário Fluxo a 10 Hz (série completa do sônico): {flux10/1e6:.1f} MB/dia (registro de 32 B)")

else:
    p("== Tabelas do datalogger: registros da torre ausentes; parte omitida ==")

p("\n== Enlace LoRa direto ao satélite (EU868, DR0 = SF12/125 kHz) ==")
for app in (38, 51):
    p(f"carga de aplicação {app} B → quadro de {app+13} B → tempo no ar {toa_s(app+13):.3f} s")
toa51 = toa_s(64); toa38 = toa_s(51)
lim_h = 36.0
p(f"ciclo de trabalho de 1 %/h na sub-faixa → {lim_h:.0f} s/h → {int(lim_h//toa51)} quadros de 51 B por hora "
  f"(ou {int(lim_h//toa38)} de 38 B)")
rows = list(csv.DictReader(open(PASS)))
dur = [float(r["duration_s"]) for r in rows]
dias = 15
p(f"AlfaCrux (perfis): {len(rows)} passagens em {dias} dias = {len(rows)/dias:.2f}/dia; duração mediana {sorted(dur)[len(dur)//2]:.0f} s; "
  f"contato {sum(dur)/dias/60:.1f} min/dia")
for nome, pdia, dur_s in (("AlfaCrux", len(rows) / dias, sorted(dur)[len(dur)//2]), ("Perceive SSO (Moreira)", 4, 10.4 * 60)):
    n_tempo = int(dur_s // toa51)
    n_pass = min(n_tempo, int(lim_h // toa51))
    bytes_pass = n_pass * 51
    p(f"{nome}: até {n_pass} quadros de 51 B por passagem (tempo permite {n_tempo}; ciclo de trabalho limita) "
      f"= {bytes_pass} B/passagem; {pdia:.2f} passagens/dia → {bytes_pass*pdia:.0f} B/dia brutos, "
      f"{0.906*bytes_pass*pdia:.0f} B/dia com PDR de 90,6 %")

p("\n== Mensagens prioritárias (dimensionamento) ==")
lotes = 48
for nome, h in (("SHA-256 completo", 32), ("SHA-256 truncado em 16 B", 16), ("SHA-256 truncado em 8 B", 8)):
    p(f"{nome}: 1 hash por lote de 30 min (3 arquivos) → {lotes*h} B/dia; 1 hash por arquivo → {lotes*3*h} B/dia; "
      f"1 hash agregado por passagem → {h} B/passagem")
p("mensagem de estado: ex. tensão da bateria, último RECORD de cada tabela, sinalizadores (~12–20 B) por passagem")
SAI.parent.mkdir(parents=True, exist_ok=True)
SAI.write_text("\n".join(L) + "\n", encoding="utf-8"); print("\n".join(L))
