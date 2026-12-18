"""Recorte da gravação válida de cada passagem emulada (campanha HIL, 08 e 09/10/2026).

Cada execução foi conduzida assim: zerar as listas do gateway e do Pluto+, conferir que os quadros
chegavam (relay encaminhando sem perfil: Doppler 0 e perda 0) e então iniciar o perfil (play). Ao fim do
perfil, o relay volta a encaminhar sem efeito. Em duas execuções o perfil foi interrompido e reiniciado.

Fases atribuídas a cada tentativa registrada pelo Pluto+:
  pre       antes do play (Doppler 0; em 09/10, profile_time_s = 0; em 08/10, antes do 1º Doppler não nulo)
  pos       no fim do perfil ou depois dele (profile_time_s >= duração do perfil)
  abortado  com perfil aplicado, mas anterior ao último reinício da execução (profile_time_s volta a cair)
  ativo     gravação válida da passagem (única fase usada nas análises por passagem)

Entrada: dados/brutos/campanha_hil_2026-10/analysis_outputs/master_packets.csv e alphacrux_channel_results/.
Saídas: dados/processados/fases_quadros_campanha.csv e dados/processados/gravacoes_validas_resumo.csv
Uso (raiz do repositório): python3 codigo/ferramentas/recorte_gravacao_valida.py
"""
from pathlib import Path
import numpy as np
import pandas as pd

RAIZ = Path(__file__).resolve().parents[2]
CAMP = RAIZ / "dados/brutos/campanha_hil_2026-10"
SAIDA = RAIZ / "dados/processados"


def duracoes(pass_ids):
    return {p: pd.read_csv(CAMP / "alphacrux_channel_results" / f"pass_{int(p):03d}_channel.csv").elapsed_s.max()
            for p in pass_ids}


def classifica(g, dur):
    g = g.sort_values("t_ev").copy()
    pt = g.profile_time_s.to_numpy(dtype=float)
    d = g.pass_id.map(dur).to_numpy(dtype=float)
    if g.campaign_day.iloc[0] == "Dia02":
        nz = np.where(g.doppler_hz.abs().to_numpy() > 1)[0]
        fase = np.array(["pre"] * len(g), dtype=object)
        fase[nz[0]:nz[-1] + 1] = "ativo"
        fase[nz[-1] + 1:] = "pos"
        fase[(~np.isnan(pt)) & (pt >= d - 1e-6)] = "pos"
    else:
        fase = np.where(pt <= 0, "pre", np.where(pt >= d - 1e-6, "pos", "ativo")).astype(object)
    ativos = np.where(fase == "ativo")[0]
    inicio = ativos[0]
    for a, b in zip(ativos, ativos[1:]):
        if pt[b] < pt[a]:
            inicio = b
    fase[[k for k in ativos if k < inicio]] = "abortado"
    g["fase"] = fase
    return g


def main():
    m = pd.read_csv(CAMP / "analysis_outputs/master_packets.csv")
    a = m[m.folder_family.str.startswith("alphacrux")].copy()
    a["t_ev"] = pd.to_datetime(a.timestamp_pluto_utc)
    dur = duracoes(a.pass_id.dropna().unique())
    a = pd.concat([classifica(g, dur) for _, g in a.groupby("experiment")])
    cols = ["campaign_day", "experiment", "pass_id", "event_id", "timestamp_pluto_utc", "profile_time_s",
            "doppler_hz", "abs_doppler_rate_hz_s", "relative_path_loss_db", "received", "fase"]
    SAIDA.mkdir(exist_ok=True)
    a[cols].to_csv(SAIDA / "fases_quadros_campanha.csv", index=False)
    linhas = []
    for exp, g in a.groupby("experiment", sort=False):
        v = g[g.fase == "ativo"]
        linhas.append(dict(
            dia=g.campaign_day.iloc[0], execucao=exp, passagem=int(g.pass_id.iloc[0]),
            duracao_perfil_s=dur[g.pass_id.iloc[0]], tentativas=len(g),
            pre=int((g.fase == "pre").sum()), abortado=int((g.fase == "abortado").sum()),
            pos=int((g.fase == "pos").sum()), validas=len(v), recebidas=int(v.received.sum()),
            perdidas_pre=int(((g.fase == "pre") & (g.received == 0)).sum()),
            inicio_utc=v.t_ev.min(), fim_utc=v.t_ev.max(),
            t_perfil_inicio_s=v.profile_time_s.min(), t_perfil_fim_s=v.profile_time_s.max(),
            doppler_inicio_hz=round(v.sort_values("t_ev").doppler_hz.iloc[0]),
            doppler_fim_hz=round(v.sort_values("t_ev").doppler_hz.iloc[-1])))
    r = pd.DataFrame(linhas).sort_values(["dia", "inicio_utc"])
    r.to_csv(SAIDA / "gravacoes_validas_resumo.csv", index=False)
    print(r.to_string(index=False))
    print(a.groupby("fase").received.agg(["sum", "count"]))


if __name__ == "__main__":
    main()
