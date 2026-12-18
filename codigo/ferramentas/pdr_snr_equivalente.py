"""PDR abaixo e acima de 275 Hz/s com SNR equivalente: passagens de 09/10, perda relativa aplicada de 0 a 2 dB,
somente quadros da gravação válida (fase "ativo" do recorte de recorte_gravacao_valida.py).
Entradas: dados/brutos/campanha_hil_2026-10/analysis_outputs/master_packets.csv e
dados/processados/fases_quadros_campanha.csv. Saída: dados/processados/pdr_snr_equivalente.txt."""
from pathlib import Path
import pandas as pd
from scipy.stats import beta

RAIZ = Path(__file__).resolve().parents[2]
m = pd.read_csv(RAIZ / "dados/brutos/campanha_hil_2026-10/analysis_outputs/master_packets.csv")
f = pd.read_csv(RAIZ / "dados/processados/fases_quadros_campanha.csv")[["experiment", "event_id", "fase"]]
A = m[m.folder_family.isin(["alphacrux_fixed", "alphacrux_hopping"]) & (m.packet_class == "data")]
A = A.merge(f, on=["experiment", "event_id"], how="left")
faixa = A[A.relative_path_loss_db.between(0, 2)]
S = faixa[faixa.fase == "ativo"]


def cp(k, n, a=0.05):
    lo = 0.0 if k == 0 else beta.ppf(a / 2, k, n - k + 1)
    hi = 1.0 if k == n else beta.ppf(1 - a / 2, k + 1, n - k)
    return lo, hi


linhas = [f"Quadros de 09/10 com perda relativa de 0 a 2 dB: {len(faixa)}; fora da gravação válida (excluídos): {len(faixa) - len(S)}"]
for rot, T in (("< 275 Hz/s", S[S.abs_doppler_rate_hz_s < 275]), (">= 275 Hz/s", S[S.abs_doppler_rate_hz_s >= 275])):
    k, n = int(T.received.sum()), len(T)
    lo, hi = cp(k, n)
    linhas.append(f"{rot}: {k}/{n} = {100*k/n:.1f} % (IC 95 % Clopper-Pearson: {100*lo:.1f}-{100*hi:.1f} %)")
(RAIZ / "dados/processados/pdr_snr_equivalente.txt").write_text("\n".join(linhas) + "\n", encoding="utf-8")
print("\n".join(linhas))
