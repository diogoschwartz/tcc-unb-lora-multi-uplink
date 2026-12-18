"""Concordância da bancada: queda do RSSIS e do SNR nos degraus de perda sem Doppler (09/10, T03) e diferença
entre o desvio de frequência estimado pelo gateway e o Doppler aplicado pelo Pluto+ (gravações válidas, quadros recebidos).
Entradas: dados/brutos/campanha_hil_2026-10 (T03 e analysis_outputs/master_packets.csv) e
dados/processados/fases_quadros_campanha.csv. Saída: dados/processados/validacao_bancada_concordancia.csv."""
import importlib.util
from pathlib import Path
import pandas as pd
from scipy import stats

RAIZ = Path(__file__).resolve().parents[2]
CAMP = RAIZ / "dados/brutos/campanha_hil_2026-10"
ATRASO = 0.89
BIN = 30.5

spec = importlib.util.spec_from_file_location("asp", RAIZ / "codigo/analise_campanha/analyze_static_power_steps.py")
asp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(asp)
exp = CAMP / "Dia03_TestePotDigitalPluto_SF12"
steps = asp.build_steps(asp.read_csv(exp / "T03_perda_estatica_planejada.csv"))
gw = asp.read_csv(exp / "doppler_teste_2.csv")
t0 = asp.parse_utc_z(gw[0]["received_at"])
q = []
for r in gw:
    st = asp.step_for_elapsed(steps, (asp.parse_utc_z(r["received_at"]) - t0).total_seconds())
    if st:
        q.append((st["test_step"], float(st["relative_path_loss_db"]), float(r["snr_db"]), float(r["rssis_dbm"])))
q = pd.DataFrame(q, columns=["deg", "L", "snr", "rssis"])
for c in ("snr", "rssis"):
    q["q_" + c] = q[q.deg == "A_baseline"][c].mean() - q[c]

m = pd.read_csv(CAMP / "analysis_outputs/master_packets.csv")
fases = pd.read_csv(RAIZ / "dados/processados/fases_quadros_campanha.csv")
fases = fases[fases.fase == "ativo"][["experiment", "event_id", "fase"]]
assert not fases.duplicated(["experiment", "event_id"]).any()
val = m[m.folder_family.str.startswith("alphacrux")].merge(fases, on=["experiment", "event_id"], validate="many_to_one")
assert len(val) == 545 and val.received.sum() == 494
r = val[(val.received == 1) & val.gateway_foff.notna()].copy()
n_total = len(r)
r["dif"] = -r.gateway_foff - r.doppler_hz
r = r[(r.dif - r.dif.median()).abs() < 1000]
vies = r.dif.mean()
r["dif_corr"] = -r.gateway_foff - (r.doppler_hz - r.doppler_rate_hz_s * ATRASO)
r["dif_corr"] -= r.dif_corr.mean()
r["dif_sv"] = r.dif - vies
sd = r.dif_corr.std()
loa = 1.96 * sd
lr = stats.linregress(r.doppler_hz, -r.gateway_foff)
tt = stats.t.ppf(.975, len(r) - 2)

lin = []
for c in ("rssis", "snr"):
    sl = stats.linregress(q.L, q["q_" + c])
    t2 = stats.t.ppf(.975, len(q) - 2)
    g = q.groupby("deg", sort=False)["q_" + c].agg(["mean", "std"])
    lin.append(dict(medida=c, n=len(q), inclinacao=sl.slope, ic95_inf=sl.slope - t2 * sl.stderr, ic95_sup=sl.slope + t2 * sl.stderr,
                    queda_6dB=g.loc["B_6dB", "mean"], queda_12dB=g.loc["C_12_31dB", "mean"], retorno=g.loc["D_return", "mean"],
                    dp_medio_degrau=g["std"].mean()))
lin.append(dict(medida="doppler", n=len(r), n_antes_exclusao=n_total, inclinacao=lr.slope, ic95_inf=lr.slope - tt * lr.stderr,
                ic95_sup=lr.slope + tt * lr.stderr, desloc_fixo_hz=vies, dp_hz=sd, loa_hz=loa, eam_hz=r.dif_corr.abs().mean(),
                max_abs_hz=r.dif_corr.abs().max(), frac_1bin=(r.dif_corr.abs() <= BIN).mean(), max_sem_atraso_hz=r.dif_sv.max(),
                atraso_s=ATRASO))
saida = pd.DataFrame(lin)
saida.to_csv(RAIZ / "dados/processados/validacao_bancada_concordancia.csv", index=False)
print(saida.T.to_string())
