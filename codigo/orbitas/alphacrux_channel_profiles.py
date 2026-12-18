#!/usr/bin/env python3

from pathlib import Path
from datetime import timedelta
import os
import tempfile

import numpy as np
import pandas as pd

os.environ.setdefault(
    "MPLCONFIGDIR",
    str(Path(tempfile.gettempdir()) / "matplotlib-cache"),
)
os.environ.setdefault(
    "XDG_CACHE_HOME",
    str(Path(tempfile.gettempdir()) / "xdg-cache"),
)

from alphacrux_doppler import (
    C_M_S,
    FC_HZ,
    SAMPLE_STEP_S,
    SAT_NAME,
    build_satellites,
    download_gp_history,
    get_candidate_passes,
    refine_pass,
    state_at_times,
    ts,
)

OUTPUT_DIR = Path("alphacrux_channel_results")
OUTPUT_DIR.mkdir(exist_ok=True)

PATH_LOSS_REFERENCE = "minimum"
REFERENCE_RANGE_KM = 500.0

T_PACKET_S = {
    7: 2.466 * 2 ** (7 - 12),
    9: 2.466 * 2 ** (9 - 12),
    12: 2.466,
}

def fspl_db_from_range(range_km):
    range_m = np.asarray(range_km) * 1000.0

    return 20.0 * np.log10(
        4.0 * np.pi * range_m * FC_HZ / C_M_S
    )

def reference_fspl_db(df):
    if PATH_LOSS_REFERENCE == "minimum":
        return df["fspl_db"].min()

    if PATH_LOSS_REFERENCE == "fixed_range":
        return float(
            fspl_db_from_range(REFERENCE_RANGE_KM)
        )

    raise ValueError(
        "PATH_LOSS_REFERENCE deve ser 'minimum' ou 'fixed_range'."
    )

def analyse_channel_pass(pass_number, pass_times, tle):
    aos = pass_times["aos"]
    los = pass_times["los"]
    tca = pass_times["tca"]

    duration_s = (los - aos).total_seconds()

    elapsed = np.arange(
        0.0,
        duration_s + 0.5 * SAMPLE_STEP_S,
        SAMPLE_STEP_S,
    )
    elapsed = elapsed[elapsed <= duration_s]

    datetimes = [
        aos + timedelta(seconds=float(s))
        for s in elapsed
    ]

    sky_times = ts.from_datetimes(datetimes)

    (
        elevation,
        azimuth,
        range_km,
        range_rate_m_s,
        doppler_hz,
        sat_altitude_km,
    ) = state_at_times(
        tle["sat"],
        sky_times,
    )

    doppler_rate_hz_s = np.gradient(
        doppler_hz,
        elapsed,
    )

    df = pd.DataFrame({
        "utc": [
            d.isoformat()
            for d in datetimes
        ],
        "elapsed_s": elapsed,
        "azimuth_deg": azimuth,
        "elevation_deg": elevation,
        "range_km": range_km,
        "range_rate_m_s": range_rate_m_s,
        "doppler_hz": doppler_hz,
        "doppler_rate_hz_s": doppler_rate_hz_s,
    })

    df["fspl_db"] = fspl_db_from_range(
        df["range_km"]
    )

    fspl_ref_db = reference_fspl_db(df)

    df["relative_path_loss_db"] = (
        df["fspl_db"] - fspl_ref_db
    )

    df["amplitude_scale"] = (
        10.0 ** (
            -df["relative_path_loss_db"] / 20.0
        )
    )

    for sf, t_packet_s in T_PACKET_S.items():
        df[f"delta_f_packet_sf{sf}_hz"] = (
            df["doppler_rate_hz_s"].abs()
            * t_packet_s
        )

    idx_tca = (
        df["elapsed_s"]
        - (tca - aos).total_seconds()
    ).abs().idxmin()

    idx_max_abs_rate = (
        df["doppler_rate_hz_s"].abs().idxmax()
    )

    idx_max_abs_doppler = (
        df["doppler_hz"].abs().idxmax()
    )

    idx_max_elevation = (
        df["elevation_deg"].idxmax()
    )

    summary = {
        "pass_id": pass_number,
        "aos_utc": aos.isoformat(),
        "tca_utc": tca.isoformat(),
        "los_utc": los.isoformat(),
        "duration_s": duration_s,
        "tle_epoch_utc": tle["epoch"].isoformat(),
        "fc_hz": FC_HZ,
        "path_loss_reference": PATH_LOSS_REFERENCE,
        "reference_range_km": (
            REFERENCE_RANGE_KM
            if PATH_LOSS_REFERENCE == "fixed_range"
            else np.nan
        ),
        "fspl_reference_db": fspl_ref_db,
        "max_elevation_deg": df.loc[
            idx_max_elevation,
            "elevation_deg",
        ],
        "min_range_km": df["range_km"].min(),
        "max_range_km": df["range_km"].max(),
        "fspl_min_db": df["fspl_db"].min(),
        "fspl_max_db": df["fspl_db"].max(),
        "fspl_at_tca_db": df.loc[
            idx_tca,
            "fspl_db",
        ],
        "relative_path_loss_max_db": df[
            "relative_path_loss_db"
        ].max(),
        "amplitude_scale_min": df[
            "amplitude_scale"
        ].min(),
        "max_abs_doppler_hz": df[
            "doppler_hz"
        ].abs().max(),
        "doppler_at_tca_hz": df.loc[
            idx_tca,
            "doppler_hz",
        ],
        "max_abs_doppler_rate_hz_s": df[
            "doppler_rate_hz_s"
        ].abs().max(),
        "elapsed_max_abs_rate_s": df.loc[
            idx_max_abs_rate,
            "elapsed_s",
        ],
        "doppler_at_max_abs_rate_hz": df.loc[
            idx_max_abs_rate,
            "doppler_hz",
        ],
        "elevation_at_max_abs_rate_deg": df.loc[
            idx_max_abs_rate,
            "elevation_deg",
        ],
        "elapsed_max_abs_doppler_s": df.loc[
            idx_max_abs_doppler,
            "elapsed_s",
        ],
        "delta_f_packet_sf7_max_hz": df[
            "delta_f_packet_sf7_hz"
        ].max(),
        "delta_f_packet_sf9_max_hz": df[
            "delta_f_packet_sf9_hz"
        ].max(),
        "delta_f_packet_sf12_max_hz": df[
            "delta_f_packet_sf12_hz"
        ].max(),
    }

    profile_file = (
        OUTPUT_DIR
        / f"pass_{pass_number:03d}_channel.csv"
    )

    df.to_csv(
        profile_file,
        index=False,
    )

    return summary

def main():
    print()
    print("========================================")
    print(f" {SAT_NAME} orbital channel profiles")
    print("========================================")

    records = download_gp_history()
    satellites = build_satellites(records)

    print(f"TLEs validos: {len(satellites)}")
    print("Buscando passagens...")

    candidates = get_candidate_passes(satellites)
    print(f"{len(candidates)} passagens candidatas.")

    summaries = []

    for i, candidate in enumerate(candidates, start=1):
        refined, tle = refine_pass(candidate, satellites)

        summary = analyse_channel_pass(
            i,
            refined,
            tle,
        )

        summaries.append(summary)

    summary_df = pd.DataFrame(summaries)

    summary_file = OUTPUT_DIR / "channel_passes_summary.csv"
    summary_df.to_csv(summary_file, index=False)

    ranked_file = (
        OUTPUT_DIR
        / "channel_passes_ranked_by_rate.csv"
    )
    summary_df.sort_values(
        "max_abs_doppler_rate_hz_s",
        ascending=False,
    ).to_csv(
        ranked_file,
        index=False,
    )

    print()
    print("Arquivos gerados em:")
    print(f"  {OUTPUT_DIR.resolve()}")
    print()
    print("Resumo:")
    print(f"  {summary_file.name}")
    print(f"  {ranked_file.name}")
    print()
    print("Colunas novas por perfil:")
    print("  fspl_db")
    print("  relative_path_loss_db")
    print("  amplitude_scale")
    print("  delta_f_packet_sf7_hz")
    print("  delta_f_packet_sf9_hz")
    print("  delta_f_packet_sf12_hz")

if __name__ == "__main__":
    main()
