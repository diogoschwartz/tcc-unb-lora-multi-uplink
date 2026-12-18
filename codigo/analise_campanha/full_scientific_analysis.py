#!/usr/bin/env python3
"""Pareia os registros do Pluto+ e do gateway e gera master_packets.csv, pass_summary.csv e matching_diagnostics.csv."""

from __future__ import annotations

import json
import math
import re
import statistics
from dataclasses import dataclass
from pathlib import Path
import os
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
from scipy.stats import beta

ROOT = Path(os.environ.get("TCC_CAMPAIGN_ROOT", Path(__file__).resolve().parents[2] / "dados/brutos/campanha_hil_2026-10")).expanduser().resolve()
OUT_DIR = ROOT / "analysis_outputs"

MADRID = ZoneInfo("Europe/Madrid")
T_PACKET_DEFAULT_S = 2.466304

def rel(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()

def read_csv(path: Path | None) -> pd.DataFrame:
    if not path or not path.exists():
        return pd.DataFrame()
    return pd.read_csv(path)

def read_json(path: Path | None) -> dict[str, Any]:
    if not path or not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)

def first_match(directory: Path, pattern: str) -> Path | None:
    matches = sorted(directory.glob(pattern))
    return matches[0] if matches else None

def to_num(value: Any) -> float:
    if value is None:
        return math.nan
    try:
        if pd.isna(value):
            return math.nan
    except TypeError:
        pass
    text = str(value).strip()
    if text == "":
        return math.nan
    try:
        return float(text)
    except ValueError:
        return math.nan


def extract_first_int(pattern: str, text: str) -> str:
    match = re.search(pattern, text, flags=re.IGNORECASE)
    return match.group(1).lstrip("0") or "0" if match else ""

def campaign_day(directory: Path) -> str:
    text = str(directory)
    if "DIA 2" in text or "Dia02_" in directory.name:
        return "Dia02"
    return "Dia03"

def classify_folder(directory_name: str) -> str:
    name = directory_name.upper()
    if "ISO" in name:
        return "iso_baseline"
    if "BASELINE" in name:
        return "strong_baseline"
    if "DOPLERMAX" in name or "DOPPLERMAX" in name or "DOPMAX" in name:
        return "strong_static_doppler"
    if "TESTECRECENTEATENUACAO" in name:
        return "attenuation_sweep"
    if "TESTEPERTO25ATENUACAO" in name:
        return "attenuation_near_25"
    if "TESTEPOTDIGITAL" in name:
        return "static_power_steps"
    if "HOPPING" in name:
        return "alphacrux_hopping"
    if "ALPHACRUZ" in name or "ALPHACRUZ" in name.replace("APLHACRUZ", "ALPHACRUZ") or "APLHA" in name:
        return "alphacrux_strong" if "DIA02" in name or "STRONG" in name else "alphacrux_fixed"
    return "other"

def canonical_experiment(directory: Path) -> str:
    return directory.name.removeprefix("Dia03_").removeprefix("Dia02_")

def canonical_pass_id(directory: Path) -> str:
    name = directory.name.replace("AplhaCruz", "AlphaCruz").replace("APLHA", "ALPHA")
    return extract_first_int(r"ALPHACRUZ(\d+)", name) or extract_first_int(r"AFX0*(\d+)", name)

def canonical_orbital_csv(directory: Path, config: dict[str, Any]) -> str:
    pass_id = canonical_pass_id(directory)
    if pass_id:
        candidate = ROOT / "alphacrux_channel_results" / f"pass_{int(pass_id):03d}_channel.csv"
        if candidate.exists():
            return rel(candidate)
    csv_name = str(config.get("csv", {}).get("name", "") or "")
    if csv_name:
        candidate = directory / csv_name
        if candidate.exists():
            return rel(candidate)
        candidate = ROOT / "alphacrux_channel_results" / csv_name
        if candidate.exists():
            return rel(candidate)
    static = directory / "T03_perda_estatica_planejada.csv"
    if static.exists():
        return rel(static)
    return ""

def experiment_dirs_all() -> list[Path]:
    return sorted(
        path
        for path in ROOT.rglob("*")
        if path.is_dir()
        and "analysis_outputs" not in path.parts
        and first_match(path, "*_configuracoes.json")
    )

def parse_pluto_local(series: pd.Series) -> pd.Series:
    parsed = pd.to_datetime(series, errors="coerce")
    return parsed.dt.tz_localize(MADRID, nonexistent="NaT", ambiguous="NaT").dt.tz_convert("UTC")

def parse_gateway_utc(series: pd.Series) -> pd.Series:
    return pd.to_datetime(series, errors="coerce", utc=True)

def clopper_pearson(k: int, n: int, alpha: float = 0.05) -> tuple[float, float]:
    if n <= 0:
        return math.nan, math.nan
    low = 0.0 if k == 0 else beta.ppf(alpha / 2, k, n - k + 1)
    high = 1.0 if k == n else beta.ppf(1 - alpha / 2, k + 1, n - k)
    return float(low), float(high)

def interp_profile(profile: pd.DataFrame, elapsed_s: float, column: str) -> float:
    if profile.empty or column not in profile.columns or "elapsed_s" not in profile.columns or math.isnan(elapsed_s):
        return math.nan
    x = pd.to_numeric(profile["elapsed_s"], errors="coerce").to_numpy(dtype=float)
    y = pd.to_numeric(profile[column], errors="coerce").to_numpy(dtype=float)
    mask = np.isfinite(x) & np.isfinite(y)
    if mask.sum() < 2:
        return math.nan
    x = x[mask]
    y = y[mask]
    order = np.argsort(x)
    x = x[order]
    y = y[order]
    if elapsed_s < x[0] or elapsed_s > x[-1]:
        return math.nan
    return float(np.interp(elapsed_s, x, y))

def infer_elapsed_from_profile(profile: pd.DataFrame, doppler_hz: float, rate_hz_s: float) -> float:
    if profile.empty or "elapsed_s" not in profile.columns or "doppler_hz" not in profile.columns:
        return math.nan
    if (math.isnan(doppler_hz) or abs(doppler_hz) < 1e-9) and (math.isnan(rate_hz_s) or abs(rate_hz_s) < 1e-9):
        return math.nan
    elapsed = pd.to_numeric(profile["elapsed_s"], errors="coerce").to_numpy(dtype=float)
    doppler = pd.to_numeric(profile["doppler_hz"], errors="coerce").to_numpy(dtype=float)
    mask = np.isfinite(elapsed) & np.isfinite(doppler)
    if mask.sum() == 0:
        return math.nan
    score = np.abs(doppler[mask] - doppler_hz)
    if "doppler_rate_hz_s" in profile.columns and not math.isnan(rate_hz_s):
        rate = pd.to_numeric(profile["doppler_rate_hz_s"], errors="coerce").to_numpy(dtype=float)[mask]
        rmask = np.isfinite(rate)
        score[rmask] = score[rmask] + 15.0 * np.abs(rate[rmask] - rate_hz_s)
    idx = int(np.argmin(score))
    return float(elapsed[mask][idx])


def tca_elapsed_from_profile(profile: pd.DataFrame) -> float:
    if profile.empty or "elapsed_s" not in profile.columns:
        return math.nan
    if "range_km" in profile.columns:
        idx = pd.to_numeric(profile["range_km"], errors="coerce").idxmin()
        return to_num(profile.loc[idx, "elapsed_s"])
    if "elevation_deg" in profile.columns:
        idx = pd.to_numeric(profile["elevation_deg"], errors="coerce").idxmax()
        return to_num(profile.loc[idx, "elapsed_s"])
    return math.nan

@dataclass
class MatchResult:
    gateway_index: int | None
    dt_s: float

def estimate_gateway_delay_s(pluto_times: pd.Series, gateway_times: pd.Series) -> float:
    pluto = pluto_times.dropna().sort_values().to_numpy()
    gateway = gateway_times.dropna().sort_values().to_numpy()
    if len(pluto) == 0 or len(gateway) == 0:
        return math.nan
    deltas: list[float] = []
    p_sec = np.array([pd.Timestamp(t).timestamp() for t in pluto])
    for gt in gateway:
        g_sec = pd.Timestamp(gt).timestamp()
        idx = int(np.argmin(np.abs(p_sec - g_sec)))
        delta = g_sec - p_sec[idx]
        if 0 <= delta <= 12:
            deltas.append(delta)
    if deltas:
        return float(statistics.median(deltas))
    return 4.5

def match_gateway_to_pluto(pluto: pd.DataFrame, gateway: pd.DataFrame, tolerance_s: float = 5.2) -> tuple[dict[int, MatchResult], float]:
    if pluto.empty or gateway.empty or "pluto_time_utc" not in pluto.columns or "gateway_time_utc" not in gateway.columns:
        return {}, math.nan
    delay = estimate_gateway_delay_s(pluto["pluto_time_utc"], gateway["gateway_time_utc"])
    if math.isnan(delay):
        return {}, delay

    available = set(gateway.index.tolist())
    matches: dict[int, MatchResult] = {}
    gateway_seconds = {idx: row.gateway_time_utc.timestamp() for idx, row in gateway.iterrows() if pd.notna(row.gateway_time_utc)}
    for pidx, row in pluto.sort_values("pluto_time_utc").iterrows():
        if pd.isna(row.pluto_time_utc):
            continue
        target = row.pluto_time_utc.timestamp() + delay
        best_idx = None
        best_dt = math.inf
        for gidx in list(available):
            if gidx not in gateway_seconds:
                continue
            dt_s = gateway_seconds[gidx] - target
            abs_dt = abs(dt_s)
            if abs_dt < best_dt:
                best_dt = abs_dt
                best_idx = gidx
        if best_idx is not None and best_dt <= tolerance_s:
            matches[pidx] = MatchResult(gateway_index=best_idx, dt_s=gateway_seconds[best_idx] - target)
            available.remove(best_idx)
    return matches, delay

def loss_classification(row: pd.Series) -> str:
    if int(row.get("received", 0)) == 1:
        return ""
    if row.get("relay_tx_ok", 0) != 1:
        return "B_relay_artifact"
    attempted = to_num(row.get("tx_blocks_attempted"))
    ok = to_num(row.get("tx_blocks_ok"))
    if not math.isnan(attempted) and not math.isnan(ok) and ok < attempted:
        return "B_relay_artifact"
    for col in ["rx_errors_delta", "tx_errors_delta", "late_delta", "slow_delta"]:
        value = to_num(row.get(col))
        if not math.isnan(value) and value > 0:
            return "B_relay_artifact"
    if math.isnan(to_num(row.get("pluto_rx_peak_dbfs"))):
        return "C_tx_absent_or_unobserved"
    return "A_probable_lora_channel_or_gateway"

def build_manifest(experiment_dirs: list[Path]) -> pd.DataFrame:
    rows = []
    for directory in experiment_dirs:
        config_path = first_match(directory, "*_configuracoes.json")
        config = read_json(config_path)
        pluto_path = first_match(directory, "*_pluto.csv")
        gateway_path = first_match(directory, "doppler_teste*.csv")
        packets_path = first_match(directory, "*_pacotes.csv")
        rx2_path = first_match(directory, "*_recebidos_rx2.csv")
        hist_path = first_match(directory, "*_historico_rx.csv")
        pass_id = canonical_pass_id(directory)
        rows.append(
            {
                "experiment": canonical_experiment(directory),
                "campaign_day": campaign_day(directory),
                "directory": directory.name,
                "folder_family": classify_folder(directory.name),
                "canonical_pass_id": pass_id,
                "config_experiment_id": config.get("experiment_id", ""),
                "orbital_csv": canonical_orbital_csv(directory, config),
                "config_csv_name": config.get("csv", {}).get("name", ""),
                "channel_mode": "hopping" if "HOPPING" in directory.name.upper() else "fixed_or_unspecified",
                "sf": config.get("relay", {}).get("sf", ""),
                "bw_hz": config.get("relay", {}).get("bw_hz", ""),
                "payload_len": config.get("relay", {}).get("payload_len", ""),
                "center_hz": config.get("relay", {}).get("center_hz", ""),
                "tx_gain_up": config.get("relay", {}).get("tx_gain_up", ""),
                "tx_gain_dn": config.get("relay", {}).get("tx_gain_dn", ""),
                "scale_up": config.get("relay", {}).get("scale_up", ""),
                "scale_dn": config.get("relay", {}).get("scale_dn", ""),
                "power_mode": config.get("power", {}).get("power_mode", config.get("csv", {}).get("power_mode", "")),
                "doppler_kind": config.get("doppler", {}).get("kind", ""),
                "csv_direction": config.get("csv", {}).get("direction", ""),
                "pluto_file": rel(pluto_path) if pluto_path else "",
                "gateway_file": rel(gateway_path) if gateway_path else "",
                "pacotes_file": rel(packets_path) if packets_path else "",
                "rx2_file": rel(rx2_path) if rx2_path else "",
                "historico_rx_file": rel(hist_path) if hist_path else "",
                "notes": "folder_pass_id_used_when_metadata_conflicts" if pass_id else "",
            }
        )
    return pd.DataFrame(rows)

def build_master_packets(experiment_dirs: list[Path]) -> tuple[pd.DataFrame, pd.DataFrame]:
    master_rows = []
    delay_rows = []
    baseline_foffs: list[float] = []

    for directory in experiment_dirs:
        gw = read_csv(first_match(directory, "doppler_teste*.csv"))
        if gw.empty or "foff_hz" not in gw.columns:
            continue
        family = classify_folder(directory.name)
        run_values = gw.get("run_doppler_value", pd.Series([""] * len(gw))).astype(str).str.strip()
        if family in {"iso_baseline", "attenuation_sweep"} or (run_values == "0").any():
            values = pd.to_numeric(gw.loc[(run_values == "0") | (family == "iso_baseline"), "foff_hz"], errors="coerce").dropna()
            baseline_foffs.extend(values.tolist())
    foff_baseline = float(statistics.median(baseline_foffs)) if baseline_foffs else 0.0

    for directory in experiment_dirs:
        config = read_json(first_match(directory, "*_configuracoes.json"))
        pluto_path = first_match(directory, "*_pluto.csv")
        gateway_path = first_match(directory, "doppler_teste*.csv")
        pluto = read_csv(pluto_path)
        gateway = read_csv(gateway_path)
        experiment = canonical_experiment(directory)
        day = campaign_day(directory)
        family = classify_folder(directory.name)
        pass_id = canonical_pass_id(directory)
        orbital_rel = canonical_orbital_csv(directory, config)
        profile = read_csv(ROOT / orbital_rel) if orbital_rel and orbital_rel.startswith("alphacrux_channel_results/") else pd.DataFrame()
        tca_elapsed = tca_elapsed_from_profile(profile)

        if not pluto.empty:
            pluto["pluto_time_utc"] = parse_pluto_local(pluto["mac_time_local"])
        if not gateway.empty:
            gateway["gateway_time_utc"] = parse_gateway_utc(gateway["received_at"])

        matches, delay = match_gateway_to_pluto(pluto, gateway)
        delay_rows.append({"experiment": experiment, "estimated_gateway_delay_s": delay, "matched_packets": len(matches), "gateway_rows": len(gateway), "pluto_events": len(pluto)})

        for pidx, prow in pluto.iterrows():
            grow = None
            match_dt_s = math.nan
            if pidx in matches:
                match = matches[pidx]
                if match.gateway_index is not None:
                    grow = gateway.loc[match.gateway_index]
                    match_dt_s = match.dt_s

            duration_s = to_num(prow.get("duration_ms")) / 1000.0
            if math.isnan(duration_s):
                duration_s = T_PACKET_DEFAULT_S
            doppler_mid = to_num(prow.get("doppler_mid_hz"))
            doppler_rate = to_num(prow.get("doppler_rate_hz_s"))
            profile_time_s = to_num(prow.get("profile_time_s"))
            if math.isnan(profile_time_s):
                profile_time_s = infer_elapsed_from_profile(profile, doppler_mid, doppler_rate)
            doppler_rate = to_num(prow.get("doppler_rate_hz_s"))
            delta_f_packet = abs(doppler_rate) * duration_s if not math.isnan(doppler_rate) else math.nan
            profile_outlier = int((not math.isnan(doppler_rate) and abs(doppler_rate) > 1000) or (not math.isnan(delta_f_packet) and delta_f_packet > 2500))

            raw_received = 1 if grow is not None else 0
            analysis_received = 0 if family == "iso_baseline" else raw_received

            row: dict[str, Any] = {
                "experiment": experiment,
                "campaign_day": day,
                "folder_family": family,
                "pass_id": pass_id,
                "directory": directory.name,
                "config_experiment_id": config.get("experiment_id", ""),
                "event_id": prow.get("event_id", ""),
                "source_seq": grow.get("source_seq", math.nan) if grow is not None else math.nan,
                "f_cnt": grow.get("f_cnt", math.nan) if grow is not None else math.nan,
                "profile_time_s": profile_time_s,
                "tca_elapsed_s": tca_elapsed,
                "orbital_region": "non_orbital",
                "timestamp_pluto_utc": prow.get("pluto_time_utc", pd.NaT),
                "timestamp_gateway_utc": grow.get("gateway_time_utc", pd.NaT) if grow is not None else pd.NaT,
                "estimated_gateway_delay_s": delay,
                "match_dt_s": match_dt_s,
                "range_km": interp_profile(profile, profile_time_s, "range_km"),
                "elevation_deg": interp_profile(profile, profile_time_s, "elevation_deg"),
                "doppler_hz": doppler_mid,
                "abs_doppler_hz": abs(doppler_mid) if not math.isnan(doppler_mid) else math.nan,
                "doppler_rate_hz_s": doppler_rate,
                "abs_doppler_rate_hz_s": abs(doppler_rate) if not math.isnan(doppler_rate) else math.nan,
                "delta_f_packet_hz": delta_f_packet,
                "profile_outlier": profile_outlier,
                "fspl_db": to_num(prow.get("fspl_mid_db")) if not math.isnan(to_num(prow.get("fspl_mid_db"))) else interp_profile(profile, profile_time_s, "fspl_db"),
                "relative_path_loss_db": to_num(prow.get("path_loss_mid_db")) if not math.isnan(to_num(prow.get("path_loss_mid_db"))) else interp_profile(profile, profile_time_s, "relative_path_loss_db"),
                "amplitude_scale": to_num(prow.get("amplitude_mid")) if not math.isnan(to_num(prow.get("amplitude_mid"))) else interp_profile(profile, profile_time_s, "amplitude_scale"),
                "effective_scale": to_num(prow.get("effective_scale_mid")),
                "predicted_prx_dbm": to_num(prow.get("predicted_prx_mid_dbm")),
                "pluto_rx_peak_dbfs": to_num(prow.get("rx_peak_dbfs")),
                "pluto_rx2_during_ul_dbfs": to_num(prow.get("rx2_during_ul_dbfs")),
                "packet_class": prow.get("packet_class", ""),
                "relay_tx_ok": int(to_num(prow.get("relay_tx_ok")) == 1),
                "tx_blocks_attempted": to_num(prow.get("tx_blocks_attempted")),
                "tx_blocks_ok": to_num(prow.get("tx_blocks_ok")),
                "rx_errors_delta": to_num(prow.get("rx_errors_delta")),
                "tx_errors_delta": to_num(prow.get("tx_errors_delta")),
                "late_delta": to_num(prow.get("late_delta")),
                "slow_delta": to_num(prow.get("slow_delta")),
                "received_raw": raw_received,
                "received": analysis_received,
                "disregarded_reason": "iso_packets_before_pluto_off" if family == "iso_baseline" and raw_received else "",
                "gateway_rssi": to_num(grow.get("rssi_dbm")) if grow is not None else math.nan,
                "gateway_rssis": to_num(grow.get("rssis_dbm")) if grow is not None else math.nan,
                "gateway_snr": to_num(grow.get("snr_db")) if grow is not None else math.nan,
                "gateway_foff": to_num(grow.get("foff_hz")) if grow is not None else math.nan,
                "gateway_foff_corrected": to_num(grow.get("foff_hz")) - foff_baseline if grow is not None and not math.isnan(to_num(grow.get("foff_hz"))) else math.nan,
                "gateway_frequency_hz": to_num(grow.get("frequency_hz")) if grow is not None else math.nan,
                "gateway_channel": grow.get("channel", "") if grow is not None else "",
                "gateway_rf_chain": grow.get("rf_chain", "") if grow is not None else "",
                "gateway_gap_s": to_num(grow.get("gap_s")) if grow is not None else math.nan,
                "is_hopping": int("HOPPING" in directory.name.upper()),
                "canonical_orbital_csv": orbital_rel,
            }
            if not math.isnan(tca_elapsed) and not math.isnan(profile_time_s):
                if abs(profile_time_s - tca_elapsed) <= 50:
                    row["orbital_region"] = "tca_pm_50s"
                elif profile_time_s < tca_elapsed - 50:
                    row["orbital_region"] = "pre_tca"
                else:
                    row["orbital_region"] = "post_tca"
            master_rows.append(row)

    master = pd.DataFrame(master_rows)
    if not master.empty:
        master["loss_classification"] = master.apply(loss_classification, axis=1)
    return master, pd.DataFrame(delay_rows)

def summarize_passes(master: pd.DataFrame) -> pd.DataFrame:
    rows = []
    orbital = master[master["pass_id"].astype(str).str.len() > 0].copy()
    for (experiment, pass_id), df in orbital.groupby(["experiment", "pass_id"], dropna=False):
        n = len(df)
        k = int(df["received"].sum())
        lo, hi = clopper_pearson(k, n)
        channel_losses = df[(df["received"] == 0) & (df["loss_classification"] == "A_probable_lora_channel_or_gateway")]
        valid_df = df[df["loss_classification"] != "B_relay_artifact"]
        metric_df = df[df.get("profile_outlier", 0) != 1]
        vn = len(valid_df)
        vk = int(valid_df["received"].sum())
        vlo, vhi = clopper_pearson(vk, vn)
        tca = df[df["orbital_region"] == "tca_pm_50s"]
        tca_n = len(tca)
        tca_k = int(tca["received"].sum()) if tca_n else 0
        rows.append(
            {
                "experiment": experiment,
                "campaign_day": df["campaign_day"].iloc[0],
                "pass_id": pass_id,
                "family": df["folder_family"].iloc[0],
                "is_hopping": int(df["is_hopping"].max()),
                "N_tx": n,
                "N_rx": k,
                "raw_N_tx": n,
                "raw_N_rx": k,
                "raw_PDR": k / n if n else math.nan,
                "raw_PDR_ci95_low": lo,
                "raw_PDR_ci95_high": hi,
                "PDR": k / n if n else math.nan,
                "PDR_ci95_low": lo,
                "PDR_ci95_high": hi,
                "valid_N_tx_excluding_relay_artifact": vn,
                "valid_N_rx": vk,
                "valid_PDR": vk / vn if vn else math.nan,
                "valid_PDR_ci95_low": vlo,
                "valid_PDR_ci95_high": vhi,
                "channel_N_tx": vn,
                "channel_N_rx": vk,
                "channel_PDR": vk / vn if vn else math.nan,
                "channel_PDR_ci95_low": vlo,
                "channel_PDR_ci95_high": vhi,
                "losses_total": n - k,
                "profile_outlier_count": int(df.get("profile_outlier", pd.Series([0] * len(df))).sum()),
                "losses_probable_channel": len(channel_losses),
                "losses_relay_artifact": int(((df["received"] == 0) & (df["loss_classification"] == "B_relay_artifact")).sum()),
                "PDR_pre_tca": df.loc[df["orbital_region"] == "pre_tca", "received"].mean(),
                "N_pre_tca": int((df["orbital_region"] == "pre_tca").sum()),
                "PDR_tca_pm_50s": tca_k / tca_n if tca_n else math.nan,
                "N_tca_pm_50s": tca_n,
                "PDR_post_tca": df.loc[df["orbital_region"] == "post_tca", "received"].mean(),
                "N_post_tca": int((df["orbital_region"] == "post_tca").sum()),
                "max_abs_doppler_hz_observed": metric_df["abs_doppler_hz"].max(),
                "max_abs_rate_hz_s_observed": metric_df["abs_doppler_rate_hz_s"].max(),
                "max_delta_f_packet_hz_observed": metric_df["delta_f_packet_hz"].max(),
                "min_range_km_observed": df["range_km"].min(),
                "max_elevation_deg_observed": df["elevation_deg"].max(),
                "relative_path_loss_max_db_observed": df["relative_path_loss_db"].max(),
                "mean_gateway_rssis": df["gateway_rssis"].mean(),
                "mean_gateway_snr": df["gateway_snr"].mean(),
                "mean_predicted_prx_dbm": df["predicted_prx_dbm"].mean(),
            }
        )
    return pd.DataFrame(rows).sort_values(["pass_id", "experiment"]) if rows else pd.DataFrame()


def main() -> None:
    experiment_dirs = experiment_dirs_all()
    manifest = build_manifest(experiment_dirs)
    master, delay = build_master_packets(experiment_dirs)
    pass_summary = summarize_passes(master)
    manifest.to_csv(OUT_DIR / "experiment_manifest.csv", index=False)
    master.to_csv(OUT_DIR / "master_packets.csv", index=False)
    pass_summary.to_csv(OUT_DIR / "pass_summary.csv", index=False)
    delay.to_csv(OUT_DIR / "matching_diagnostics.csv", index=False)
    print(json.dumps({"experiments": len(manifest), "master_packets": len(master),
                      "received": int(master["received"].sum()), "passes": len(pass_summary)}, indent=2))

if __name__ == "__main__":
    main()
