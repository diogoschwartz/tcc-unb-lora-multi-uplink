"""Ensaio de isolamento (09/10, T01): tentativas registradas pelo Pluto+ com o encaminhamento desligado e recepções
do gateway nessa janela. O registro do Pluto+ tem três trechos (antes, encaminhamento desligado e depois), separados
pelo reinício da numeração dos eventos. Uma recepção conta para a janela se chegar entre a primeira tentativa do trecho
e a última somada à tolerância de pareamento (5,2 s).
Entradas: dados/brutos/campanha_hil_2026-10/Dia03_ISO_SF12. Saída: dados/processados/isolamento.csv."""
from pathlib import Path
import pandas as pd

RAIZ = Path(__file__).resolve().parents[2]
EXP = RAIZ / "dados/brutos/campanha_hil_2026-10/Dia03_ISO_SF12"
TOL = 5.2

p = pd.read_csv(EXP / "20261009_T01_ISO_SF12_CH8681_pluto.csv")
p["t"] = pd.to_datetime(p.timestamp_mac_event, unit="s", utc=True)
p["trecho"] = (p.event_id.diff() <= 0).cumsum()
g = pd.read_csv(EXP / "doppler_teste_1 (1).csv")
g["t"] = pd.to_datetime(g.received_at, utc=True)
nomes = {0: "antes", 1: "encaminhamento desligado", 2: "depois"}
lin = []
for k, s in p.groupby("trecho"):
    ini, fim = s.t.min(), s.t.max() + pd.Timedelta(seconds=TOL)
    rec = g[(g.t >= ini) & (g.t <= fim)]
    lin.append(dict(trecho=nomes[k], inicio_utc=ini, fim_utc=fim, tentativas=len(s), recepcoes=len(rec),
                    rx2_durante_uplink_dbfs_mediana=s.rx2_during_ul_dbfs.median()))
out = pd.DataFrame(lin)
assert out.loc[1, "tentativas"] == 29 and out.loc[1, "recepcoes"] == 0
out.to_csv(RAIZ / "dados/processados/isolamento.csv", index=False)
print(out.to_string(index=False))
