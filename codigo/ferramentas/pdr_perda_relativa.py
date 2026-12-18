"""Curvas da bancada usadas pela simulação, com o recorte de gravação válida.

Gera, no formato lido por NEWSim/results/rodada05/scripts/radio.py (pasta Perceive-Rodada05/dados_bancada/):
- pdr_perda_relativa.csv: PDR por faixa de perda relativa, 09/10/2026, |taxa de Doppler| < 275 Hz/s;
- pdr_by_abs_rate_bin.csv: PDR por faixa do módulo da taxa de Doppler (08/10 e 09/10).
Entradas: dados/brutos/campanha_hil_2026-10/analysis_outputs/master_packets.csv e
dados/processados/fases_quadros_campanha.csv (fase == "ativo"). Rodar na raiz do repositório.
Saída: dados/processados/simulacao_bancada/."""
from pathlib import Path
import numpy as np, pandas as pd
from scipy.stats import beta

RAIZ = Path(__file__).resolve().parents[2]
SAI = RAIZ / "dados/processados/simulacao_bancada"; SAI.mkdir(parents=True, exist_ok=True)
m = pd.read_csv(RAIZ / "dados/brutos/campanha_hil_2026-10/analysis_outputs/master_packets.csv")
f = pd.read_csv(RAIZ / "dados/processados/fases_quadros_campanha.csv")[["experiment", "event_id", "fase"]]
f = f[f.fase == "ativo"]
assert not f.duplicated(["experiment", "event_id"]).any()
V = m[m.folder_family.str.startswith("alphacrux")].merge(f, on=["experiment", "event_id"], validate="many_to_one")
assert len(V) == 545 and V.received.sum() == 494

def cp(k, n):
    return (0.0 if k == 0 else beta.ppf(.025, k, n - k + 1), 1.0 if k == n else beta.ppf(.975, k + 1, n - k))

P = V[(V.campaign_day == "Dia03") & V.relative_path_loss_db.notna() & (V.abs_doppler_rate_hz_s < 275)]
lin = []
for a, b in zip([0, 2, 4, 6, 8, 10], [2, 4, 6, 8, 10, 13]):
    L = P[(P.relative_path_loss_db >= a) & (P.relative_path_loss_db < b)]; rx = L[L.received == 1]
    lin.append(dict(perda_relativa_dB=f"{a}-{b}", recebidos=len(rx), tentativas=len(L),
                    pdr=round(len(rx) / len(L), 3), snr_mediana_recebidos_dB=round(rx.gateway_snr.median(), 1)))
pd.DataFrame(lin).to_csv(SAI / "pdr_perda_relativa.csv", index=False)

bordas = [0, 100, 200, 250, 275, 300, 320, np.inf]; rot = ["0-100", "100-200", "200-250", "250-275", "275-300", "300-320", ">320"]
lin2 = []
for r, a, b in zip(rot, bordas, bordas[1:]):
    L = V[(V.abs_doppler_rate_hz_s >= a) & (V.abs_doppler_rate_hz_s < b)]; k, n = int(L.received.sum()), len(L)
    lo, hi = cp(k, n)
    d = dict(bin=r, raw_N_tx=n, raw_N_rx=k, raw_PDR=k / n, raw_ci95_low=lo, raw_ci95_high=hi)
    d.update({c.replace("raw", "channel"): v for c, v in d.items() if c.startswith("raw")})
    lin2.append(d)
pd.DataFrame(lin2).to_csv(SAI / "pdr_by_abs_rate_bin.csv", index=False)

rx = V[(V.campaign_day == "Dia03") & (V.received == 1)]
print(pd.DataFrame(lin).to_string(index=False)); print(pd.DataFrame(lin2)[["bin", "channel_N_rx", "channel_N_tx"]].to_string(index=False))
print("SNR mínima recebida (09/10):", rx.gateway_snr.min(), "| referência (mediana 0-2 dB):", lin[0]["snr_mediana_recebidos_dB"])
