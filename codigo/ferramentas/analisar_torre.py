#!/usr/bin/env python3
"""Caracterização do arquivo consolidado da torre da FAL (objetivo 1).

Lê (somente leitura) dados/Torre_Cerrado_consolidado_1.csv, que junta três tabelas do
datalogger (Meteo, Fluxo, solo) numa grade de 10 min, e escreve um resumo em
dados/processados/torre_resumo.txt: período coberto, blocos contínuos, período de
cada tabela (pelo contador RECORD), lacunas internas, faixa da tensão da bateria e
diagnóstico do anemômetro sônico.

Uso (raiz do repositório): python3 codigo/ferramentas/analisar_torre.py
"""
from pathlib import Path
import pandas as pd

RAIZ = Path(__file__).resolve().parents[2]
ENT = RAIZ / "dados" / "Torre_Cerrado_consolidado_1.csv"
SAI = RAIZ / "dados" / "processados" / "torre_resumo.txt"

df = pd.read_csv(ENT, parse_dates=["TIMESTAMP"])
L = []
p = L.append
p(f"arquivo: {ENT.name}  linhas: {len(df)}  colunas: {len(df.columns)}  bytes: {ENT.stat().st_size}")
p(f"período: {df.TIMESTAMP.min()} → {df.TIMESTAMP.max()}")
p("colunas por tabela: " + str({t: sum(c.startswith(t + '_') for c in df.columns) for t in ("Meteo", "Fluxo", "solo")}))
df["bloco"] = (df.TIMESTAMP.diff() > pd.Timedelta("1D")).cumsum()
for b, g in df.groupby("bloco"):
    p(f"bloco {b}: {g.TIMESTAMP.min()} → {g.TIMESTAMP.max()}  ({(g.TIMESTAMP.max()-g.TIMESTAMP.min()).total_seconds()/86400:.2f} dias, {len(g)} linhas)")
for tab in ("Meteo", "Fluxo", "solo"):
    s = df[["TIMESTAMP", f"{tab}_RECORD"]].dropna()
    s = s[s[f"{tab}_RECORD"] > 0]
    tot = s.iloc[-1, 1] - s.iloc[0, 1]
    span = (s.TIMESTAMP.iloc[-1] - s.TIMESTAMP.iloc[0]).total_seconds()
    p(f"{tab}: {len(s)} linhas no arquivo; contador avança {tot:.0f} registros em {span/86400:.1f} dias → período ≈ {span/tot:.4g} s")
m = df.dropna(subset=["Meteo_RECORD"])[["TIMESTAMP", "Meteo_RECORD"]]
m = m[m.TIMESTAMP > pd.Timestamp("2026-03-10 19:00")]
falt = m[(m.Meteo_RECORD.diff() == 2)]
p(f"registros Meteo do datalogger ausentes no arquivo (salto de 2 no RECORD): {len(falt)} → registro ausente às {sorted(set((falt.TIMESTAMP - pd.Timedelta(minutes=30)).dt.strftime('%H:%M')))}")
b = df.set_index("TIMESTAMP")["Meteo_Batt_volt_Avg"].dropna()
p(f"bateria (média de 30 min): mín {b.min():.2f} V em {b.idxmin()}, mediana {b.median():.2f} V, máx {b.max():.2f} V; médias < 10,5 V: {(b < 10.5).sum()} (≈ {(b < 10.5).sum()*0.5:.1f} h)")
d = df["Fluxo_diag_sonic"].dropna()
p(f"diag_sonic ≠ 0: {(d != 0).sum()} de {len(d)}")
SAI.parent.mkdir(parents=True, exist_ok=True)
SAI.write_text("\n".join(L) + "\n", encoding="utf-8")
print("\n".join(L))
