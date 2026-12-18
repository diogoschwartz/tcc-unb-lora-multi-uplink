#!/usr/bin/env python3

import os
import json
from pathlib import Path
from datetime import datetime, timedelta, timezone

import requests
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

from skyfield.api import EarthSatellite, load, wgs84

NORAD_ID = 52160
SAT_NAME = "AlfaCrux"

STATION_LAT_DEG = -15.764899628752385
STATION_LON_DEG = -47.872582244623885
STATION_ALT_M = 1035.0

FC_HZ = 868.1e6

C_M_S = 299_792_458.0

MIN_ELEVATION_DEG = 5.0

SAMPLE_STEP_S = 1.0

START_DATE = "2023-06-01"
END_DATE   = "2023-06-15"

MEASURED_SAFE_CFO_HZ = 30_000
MEASURED_FAIL_CFO_HZ = 35_000

OUTPUT_DIR = Path("alphacrux_results")
OUTPUT_DIR.mkdir(exist_ok=True)

CACHE_FILE = OUTPUT_DIR / (
    f"gp_history_{NORAD_ID}_{START_DATE}_{END_DATE}.json"
)

def download_gp_history():
    """
    Baixa os TLEs históricos uma única vez e salva em cache.
    """

    if CACHE_FILE.exists():
        print(f"[CACHE] Usando {CACHE_FILE}")
        with open(CACHE_FILE, "r") as f:
            return json.load(f)

    username = os.getenv("SPACETRACK_USER")
    password = os.getenv("SPACETRACK_PASS")

    if not username or not password:
        raise RuntimeError(
            "Defina SPACETRACK_USER e SPACETRACK_PASS "
            "como variáveis de ambiente."
        )

    base = "https://www.space-track.org"

    session = requests.Session()

    print("[Space-Track] Fazendo login...")

    r = session.post(
        base + "/ajaxauth/login",
        data={
            "identity": username,
            "password": password,
        },
        timeout=30,
    )
    r.raise_for_status()

    end_query = (
        datetime.fromisoformat(END_DATE)
        + timedelta(days=1)
    ).date().isoformat()

    query = (
        f"{base}/basicspacedata/query/"
        f"class/gp_history/"
        f"NORAD_CAT_ID/{NORAD_ID}/"
        f"EPOCH/{START_DATE}--{end_query}/"
        f"orderby/EPOCH%20asc/"
        f"format/json"
    )

    print("[Space-Track] Baixando histórico GP/TLE...")

    r = session.get(query, timeout=60)
    r.raise_for_status()

    data = r.json()

    if not data:
        raise RuntimeError(
            "Nenhum elemento orbital foi encontrado para "
            "esse período."
        )

    print(f"[Space-Track] {len(data)} element sets recebidos.")

    with open(CACHE_FILE, "w") as f:
        json.dump(data, f, indent=2)

    return data

ts = load.timescale()

station = wgs84.latlon(
    STATION_LAT_DEG,
    STATION_LON_DEG,
    elevation_m=STATION_ALT_M,
)

def build_satellites(records):
    satellites = []

    for record in records:

        line1 = record.get("TLE_LINE1")
        line2 = record.get("TLE_LINE2")

        if not line1 or not line2:
            continue

        sat = EarthSatellite(
            line1,
            line2,
            SAT_NAME,
            ts,
        )

        epoch = sat.epoch.utc_datetime()

        if epoch.tzinfo is None:
            epoch = epoch.replace(tzinfo=timezone.utc)

        satellites.append({
            "sat": sat,
            "epoch": epoch,
            "line1": line1,
            "line2": line2,
        })

    satellites.sort(key=lambda x: x["epoch"])

    if not satellites:
        raise RuntimeError("Nenhum TLE válido encontrado.")

    return satellites

def nearest_tle(satellites, dt):
    """
    Escolhe o TLE cuja época é mais próxima
    do instante da passagem.
    """

    return min(
        satellites,
        key=lambda x: abs(
            (x["epoch"] - dt).total_seconds()
        ),
    )

def state_at_times(satellite, times):

    relative = satellite - station
    topo = relative.at(times)

    altitude, azimuth, distance_altaz = topo.altaz()

    _, _, slant_range, _, _, range_rate = (
        topo.frame_latlon_and_rates(station)
    )

    elevation_deg = np.asarray(altitude.degrees)
    azimuth_deg = np.asarray(azimuth.degrees)

    range_km = np.asarray(slant_range.km)
    range_rate_m_s = np.asarray(
        range_rate.km_per_s
    ) * 1000.0


    doppler_hz = (
        -range_rate_m_s / C_M_S * FC_HZ
    )

    sat_altitude_km = np.asarray(
        wgs84.height_of(
            satellite.at(times)
        ).km
    )

    return (
        elevation_deg,
        azimuth_deg,
        range_km,
        range_rate_m_s,
        doppler_hz,
        sat_altitude_km,
    )

def get_candidate_passes(satellites):

    start_dt = datetime.fromisoformat(
        START_DATE
    ).replace(tzinfo=timezone.utc)

    end_dt = (
        datetime.fromisoformat(END_DATE)
        + timedelta(days=1)
    ).replace(tzinfo=timezone.utc)

    candidates = []

    day = start_dt

    while day < end_dt:

        middle = day + timedelta(hours=12)

        tle = nearest_tle(satellites, middle)
        sat = tle["sat"]

        search_start = day - timedelta(minutes=20)
        search_end = day + timedelta(
            days=1,
            minutes=20,
        )

        t0 = ts.from_datetime(search_start)
        t1 = ts.from_datetime(search_end)

        times, events = sat.find_events(
            station,
            t0,
            t1,
            altitude_degrees=MIN_ELEVATION_DEG,
        )

        rise = None
        culmination = None

        for ti, event in zip(times, events):

            if event == 0:
                rise = ti
                culmination = None

            elif event == 1 and rise is not None:
                culmination = ti

            elif (
                event == 2
                and rise is not None
                and culmination is not None
            ):

                candidates.append({
                    "aos": rise.utc_datetime(),
                    "tca": culmination.utc_datetime(),
                    "los": ti.utc_datetime(),
                })

                rise = None
                culmination = None

        day += timedelta(days=1)

    candidates.sort(key=lambda p: p["tca"])

    unique = []

    for p in candidates:

        if not unique:
            unique.append(p)
            continue

        delta = abs(
            (
                p["tca"]
                - unique[-1]["tca"]
            ).total_seconds()
        )

        if delta > 60:
            unique.append(p)

    return unique

def refine_pass(candidate, satellites):

    tle = nearest_tle(
        satellites,
        candidate["tca"],
    )

    sat = tle["sat"]

    center = candidate["tca"]

    t0 = ts.from_datetime(
        center - timedelta(minutes=20)
    )
    t1 = ts.from_datetime(
        center + timedelta(minutes=20)
    )

    times, events = sat.find_events(
        station,
        t0,
        t1,
        altitude_degrees=MIN_ELEVATION_DEG,
    )

    rise = None
    culminations = []
    complete = []

    for ti, event in zip(times, events):

        if event == 0:
            rise = ti
            culminations = []

        elif event == 1 and rise is not None:
            culminations.append(ti)

        elif event == 2 and rise is not None and culminations:

            complete.append(
                (rise, culminations.copy(), ti)
            )

            rise = None
            culminations = []

    if not complete:
        return candidate, tle

    best = min(
        complete,
        key=lambda x: abs(
            (
                x[1][0].utc_datetime()
                - center
            ).total_seconds()
        ),
    )

    rise_t, culm_times, set_t = best

    best_culm = None
    best_alt = -999

    for c in culm_times:

        alt, _, _, _, _, _ = state_at_times(
            sat,
            c,
        )

        alt_value = float(
            np.atleast_1d(alt)[0]
        )

        if alt_value > best_alt:
            best_alt = alt_value
            best_culm = c

    refined = {
        "aos": rise_t.utc_datetime(),
        "tca": best_culm.utc_datetime(),
        "los": set_t.utc_datetime(),
    }

    return refined, tle

def analyse_pass(pass_number, p, tle):

    aos = p["aos"]
    los = p["los"]
    tca = p["tca"]

    duration_s = (
        los - aos
    ).total_seconds()

    elapsed = np.arange(
        0,
        duration_s + SAMPLE_STEP_S,
        SAMPLE_STEP_S,
    )

    datetimes = [
        aos + timedelta(seconds=float(s))
        for s in elapsed
    ]

    sky_times = ts.from_datetimes(datetimes)

    (
        elevation,
        azimuth,
        range_km,
        range_rate,
        doppler,
        sat_altitude,
    ) = state_at_times(
        tle["sat"],
        sky_times,
    )

    doppler_rate = np.gradient(
        doppler,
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
        "sat_altitude_km": sat_altitude,
        "range_rate_m_s": range_rate,
        "doppler_hz": doppler,
        "doppler_rate_hz_s": doppler_rate,
    })

    idx_max_el = df["elevation_deg"].idxmax()
    idx_max_abs_doppler = (
        df["doppler_hz"].abs().idxmax()
    )
    idx_max_rate = (
        df["doppler_rate_hz_s"]
        .abs()
        .idxmax()
    )

    tca_elapsed = (
        tca - aos
    ).total_seconds()

    idx_tca = (
        df["elapsed_s"] - tca_elapsed
    ).abs().idxmin()

    summary = {
        "pass_id": pass_number,

        "aos_utc": aos.isoformat(),
        "tca_utc": tca.isoformat(),
        "los_utc": los.isoformat(),

        "duration_s": duration_s,

        "tle_epoch_utc":
            tle["epoch"].isoformat(),

        "max_elevation_deg":
            df.loc[idx_max_el, "elevation_deg"],

        "azimuth_at_max_elevation_deg":
            df.loc[idx_max_el, "azimuth_deg"],

        "aos_azimuth_deg":
            df.iloc[0]["azimuth_deg"],

        "los_azimuth_deg":
            df.iloc[-1]["azimuth_deg"],

        "min_range_km":
            df["range_km"].min(),

        "sat_altitude_at_tca_km":
            df.loc[idx_tca, "sat_altitude_km"],

        "min_sat_altitude_km":
            df["sat_altitude_km"].min(),

        "max_sat_altitude_km":
            df["sat_altitude_km"].max(),

        "max_positive_doppler_hz":
            df["doppler_hz"].max(),

        "max_negative_doppler_hz":
            df["doppler_hz"].min(),

        "max_abs_doppler_hz":
            df["doppler_hz"].abs().max(),

        "doppler_at_tca_hz":
            df.loc[idx_tca, "doppler_hz"],

        "max_abs_doppler_rate_hz_s":
            df[
                "doppler_rate_hz_s"
            ].abs().max(),

        "doppler_at_max_abs_hz":
            df.loc[
                idx_max_abs_doppler,
                "doppler_hz"
            ],

        "elevation_at_max_abs_doppler_deg":
            df.loc[
                idx_max_abs_doppler,
                "elevation_deg"
            ],

        "elevation_at_max_doppler_rate_deg":
            df.loc[
                idx_max_rate,
                "elevation_deg"
            ],
    }

    max_abs = summary["max_abs_doppler_hz"]

    if max_abs <= MEASURED_SAFE_CFO_HZ:
        static_status = "dentro_da_faixa_30k"
    elif max_abs < MEASURED_FAIL_CFO_HZ:
        static_status = "zona_de_transicao_30_35k"
    else:
        static_status = "acima_de_35k"

    summary["static_cfo_status"] = static_status

    filename = (
        OUTPUT_DIR
        / f"pass_{pass_number:03d}.csv"
    )

    df.to_csv(filename, index=False)

    return summary, df

def plot_pass(df, summary, filename):

    t = df["elapsed_s"] / 60.0

    fig, (ax1, ax3) = plt.subplots(
        2,
        1,
        figsize=(10, 8),
        sharex=True,
        gridspec_kw={"height_ratios": [2, 1]},
    )

    ax1.plot(
        t,
        df["doppler_hz"] / 1000.0,
        label="Doppler",
    )

    ax1.axhline(
        30,
        linestyle="--",
        linewidth=1,
    )
    ax1.axhline(
        -30,
        linestyle="--",
        linewidth=1,
    )

    ax1.axhline(
        35,
        linestyle=":",
        linewidth=1,
    )
    ax1.axhline(
        -35,
        linestyle=":",
        linewidth=1,
    )

    ax1.set_ylabel("Doppler [kHz]")
    ax1.grid(True)

    ax2 = ax1.twinx()

    ax2.plot(
        t,
        df["elevation_deg"],
        linestyle="--",
        color="tab:orange",
        label="Elevação",
    )

    ax2.set_ylabel("Elevação [°]")

    lines = ax1.get_lines()[:1] + ax2.get_lines()
    ax1.legend(
        lines,
        [line.get_label() for line in lines],
        loc="upper right",
    )

    ax1.set_title(
        f"AlfaCrux pass {summary['pass_id']} - "
        f"Max elev. {summary['max_elevation_deg']:.1f}° - "
        f"Alt. no TCA {summary['sat_altitude_at_tca_km']:.1f} km"
    )

    ax3.plot(
        t,
        df["sat_altitude_km"],
        color="tab:green",
        label="Altitude do satélite",
    )

    ax3.set_xlabel("Tempo desde AOS [min]")
    ax3.set_ylabel("Altitude [km]")
    ax3.grid(True)
    ax3.legend(loc="upper right")
    ax3.ticklabel_format(
        axis="y",
        useOffset=False,
    )

    fig.tight_layout()
    plt.savefig(
        filename,
        dpi=180,
    )

    plt.close(fig)

def main():

    print()
    print("========================================")
    print(" AlfaCrux Doppler / UnB")
    print("========================================")

    records = download_gp_history()

    satellites = build_satellites(records)

    print(
        f"TLEs válidos: {len(satellites)}"
    )

    print(
        f"Período TLE: "
        f"{satellites[0]['epoch']} -> "
        f"{satellites[-1]['epoch']}"
    )

    print()
    print("Buscando passagens...")

    candidates = get_candidate_passes(
        satellites
    )

    print(
        f"{len(candidates)} passagens candidatas."
    )

    summaries = []
    profiles = {}

    for i, candidate in enumerate(
        candidates,
        start=1,
    ):

        refined, tle = refine_pass(
            candidate,
            satellites,
        )

        summary, df = analyse_pass(
            i,
            refined,
            tle,
        )

        summaries.append(summary)
        profiles[i] = df

    if not summaries:
        print("Nenhuma passagem encontrada.")
        return

    summary_df = pd.DataFrame(summaries)

    ranking = summary_df.sort_values(
        "max_abs_doppler_hz",
        ascending=False,
    )

    summary_df.to_csv(
        OUTPUT_DIR / "passes_summary.csv",
        index=False,
    )

    ranking.to_csv(
        OUTPUT_DIR / "passes_ranked_by_doppler.csv",
        index=False,
    )

    print()
    print("========================================")
    print(" PASSAGENS ORDENADAS POR |DOPPLER|")
    print("========================================")

    columns = [
        "pass_id",
        "aos_utc",
        "max_elevation_deg",
        "max_abs_doppler_hz",
        "max_abs_doppler_rate_hz_s",
        "min_range_km",
        "sat_altitude_at_tca_km",
        "static_cfo_status",
    ]

    display = ranking[columns].copy()

    display["max_abs_doppler_hz"] /= 1000.0

    display = display.rename(
        columns={
            "max_abs_doppler_hz":
                "max_abs_doppler_khz",
        }
    )

    print(
        display.to_string(
            index=False,
            float_format=lambda x: f"{x:.2f}",
        )
    )

    best = ranking.iloc[0]
    best_id = int(best["pass_id"])

    print()
    print("========================================")
    print(" MAIOR DOPPLER")
    print("========================================")

    print(
        f"Passagem #{best_id}"
    )

    print(
        f"AOS : {best['aos_utc']}"
    )

    print(
        f"TCA : {best['tca_utc']}"
    )

    print(
        f"LOS : {best['los_utc']}"
    )

    print(
        f"Elevação máxima: "
        f"{best['max_elevation_deg']:.2f}°"
    )

    print(
        f"Azimute AOS: "
        f"{best['aos_azimuth_deg']:.2f}°"
    )

    print(
        f"Azimute no topo: "
        f"{best['azimuth_at_max_elevation_deg']:.2f}°"
    )

    print(
        f"Azimute LOS: "
        f"{best['los_azimuth_deg']:.2f}°"
    )

    print(
        f"Distância mínima: "
        f"{best['min_range_km']:.1f} km"
    )

    print(
        f"Altitude do satélite no TCA: "
        f"{best['sat_altitude_at_tca_km']:.1f} km "
        f"(min {best['min_sat_altitude_km']:.1f} / "
        f"max {best['max_sat_altitude_km']:.1f} km)"
    )

    print(
        f"Maior Doppler positivo: "
        f"{best['max_positive_doppler_hz']/1000:.2f} kHz"
    )

    print(
        f"Maior Doppler negativo: "
        f"{best['max_negative_doppler_hz']/1000:.2f} kHz"
    )

    print(
        f"Maior |Doppler|: "
        f"{best['max_abs_doppler_hz']/1000:.2f} kHz"
    )

    print(
        f"Maior |Doppler rate|: "
        f"{best['max_abs_doppler_rate_hz_s']:.2f} Hz/s"
    )

    print(
        f"Doppler no TCA: "
        f"{best['doppler_at_tca_hz']:.2f} Hz"
    )

    print(
        f"Status vs bancada: "
        f"{best['static_cfo_status']}"
    )

    best_profile = profiles[best_id]

    best_profile.to_csv(
        OUTPUT_DIR
        / "worst_doppler_pass_profile.csv",
        index=False,
    )

    plot_pass(
        best_profile,
        best,
        OUTPUT_DIR
        / "worst_doppler_pass.png",
    )

    rate_ranking = summary_df.sort_values(
        "max_abs_doppler_rate_hz_s",
        ascending=False,
    )

    worst_rate = rate_ranking.iloc[0]

    print()
    print("========================================")
    print(" MAIOR DOPPLER RATE")
    print("========================================")

    print(
        f"Passagem #{int(worst_rate['pass_id'])}"
    )

    print(
        f"Elevação máxima: "
        f"{worst_rate['max_elevation_deg']:.2f}°"
    )

    print(
        f"Maior |df/dt|: "
        f"{worst_rate['max_abs_doppler_rate_hz_s']:.2f} Hz/s"
    )

    highest = summary_df.sort_values(
        "max_elevation_deg",
        ascending=False,
    ).iloc[0]

    print()
    print("========================================")
    print(" MAIOR ELEVAÇÃO")
    print("========================================")

    print(
        f"Passagem #{int(highest['pass_id'])}"
    )

    print(
        f"Elevação máxima: "
        f"{highest['max_elevation_deg']:.2f}°"
    )

    print()
    print(
        f"Resultados salvos em: "
        f"{OUTPUT_DIR.resolve()}"
    )

if __name__ == "__main__":
    main()
