#!/usr/bin/env python3
"""Agrupa os eventos do Pluto+ e as recepções do gateway nos degraus de perda planejados do ensaio T03 (09/10).
Registra separadamente o RSSI total e o RSSIS; a validação de amplitude usa o RSSIS."""

from __future__ import annotations

import csv
import datetime as dt
import statistics
from pathlib import Path
import os
from typing import Any


ROOT = Path(os.environ.get("TCC_CAMPAIGN_ROOT", Path(__file__).resolve().parents[2] / "dados/brutos/campanha_hil_2026-10")).expanduser().resolve()
OUT_DIR = ROOT / "analysis_outputs"
EXP_DIR = ROOT / "Dia03_TestePotDigitalPluto_SF12"


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def f(value: Any) -> float | None:
    text = str(value).strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def mean(values: list[float]) -> str:
    return f"{statistics.fmean(values):.3f}" if values else ""


def parse_utc_z(value: str) -> dt.datetime:
    return dt.datetime.fromisoformat(value.replace("Z", "+00:00"))


def fmt_delta(actual: str, expected: str) -> str:
    a = f(actual)
    e = f(expected)
    return "" if a is None or e is None else f"{a - e:.3f}"


def build_steps(plan_rows: list[dict[str, str]]) -> list[dict[str, Any]]:
    starts: dict[str, dict[str, str]] = {}
    ends: dict[str, float] = {}
    for row in plan_rows:
        step = row["test_step"]
        elapsed = f(row["elapsed_s"])
        if elapsed is None:
            continue
        starts.setdefault(step, row)
        ends[step] = max(ends.get(step, elapsed), elapsed)

    ordered_steps = []
    for step, row in starts.items():
        start = f(row["elapsed_s"])
        end = ends[step]
        ordered_steps.append(
            {
                "test_step": step,
                "start_s": start,
                "end_s": end,
                "expected_rssi_dbm": row["expected_rssi_dbm"],
                "expected_snr_db": row["expected_snr_db"],
                "relative_path_loss_db": row["relative_path_loss_db"],
                "amplitude_scale": row["amplitude_scale"],
            }
        )
    ordered_steps.sort(key=lambda row: row["start_s"])
    return ordered_steps


def step_for_elapsed(steps: list[dict[str, Any]], elapsed_s: float) -> dict[str, Any] | None:
    for index, step in enumerate(steps):
        start = step["start_s"]
        end = step["end_s"]
        is_last = index == len(steps) - 1
        if start <= elapsed_s <= end if is_last else start <= elapsed_s < end:
            return step
    return None


def main() -> None:
    plan = read_csv(EXP_DIR / "T03_perda_estatica_planejada.csv")
    pluto = read_csv(EXP_DIR / "20261009_T03_POWERSTATIC_SF12_CH8681_pluto.csv")
    gateway = read_csv(EXP_DIR / "doppler_teste_2.csv")

    steps = build_steps(plan)
    gateway_t0 = parse_utc_z(gateway[0]["received_at"]) if gateway else None

    per_step: dict[str, dict[str, Any]] = {
        step["test_step"]: {
            **step,
            "pluto_count": 0,
            "gateway_count": 0,
            "gateway_f_cnts": [],
            "gateway_rssi_total_values": [],
            "gateway_rssis_values": [],
            "gateway_snr_values": [],
            "pluto_rx2_values": [],
            "pluto_path_loss_mid_values": [],
        }
        for step in steps
    }

    for row in pluto:
        elapsed = f(row.get("profile_time_s"))
        if elapsed is None:
            continue
        step = step_for_elapsed(steps, elapsed)
        if not step:
            continue
        bucket = per_step[step["test_step"]]
        bucket["pluto_count"] += 1
        for source_col, target_col in [
            ("rx2_during_ul_dbfs", "pluto_rx2_values"),
            ("path_loss_mid_db", "pluto_path_loss_mid_values"),
        ]:
            value = f(row.get(source_col))
            if value is not None:
                bucket[target_col].append(value)

    for row in gateway:
        if gateway_t0 is None:
            continue
        elapsed = (parse_utc_z(row["received_at"]) - gateway_t0).total_seconds()
        step = step_for_elapsed(steps, elapsed)
        if not step:
            continue
        bucket = per_step[step["test_step"]]
        bucket["gateway_count"] += 1
        if row.get("f_cnt"):
            bucket["gateway_f_cnts"].append(row["f_cnt"])
        for source_col, target_col in [
            ("rssi_dbm", "gateway_rssi_total_values"),
            ("rssis_dbm", "gateway_rssis_values"),
            ("snr_db", "gateway_snr_values"),
        ]:
            value = f(row.get(source_col))
            if value is not None:
                bucket[target_col].append(value)

    rows = []
    for step in steps:
        bucket = per_step[step["test_step"]]
        gateway_rssi_mean = mean(bucket["gateway_rssi_total_values"])
        gateway_snr_mean = mean(bucket["gateway_snr_values"])
        rows.append(
            {
                "test_step": bucket["test_step"],
                "start_s": f"{bucket['start_s']:.3f}",
                "end_s": f"{bucket['end_s']:.3f}",
                "relative_path_loss_db": bucket["relative_path_loss_db"],
                "amplitude_scale": bucket["amplitude_scale"],
                "expected_rssi_dbm": bucket["expected_rssi_dbm"],
                "gateway_rssi_total_dbm_mean": gateway_rssi_mean,
                "gateway_rssis_dbm_mean": mean(bucket["gateway_rssis_values"]),
                "expected_snr_db": bucket["expected_snr_db"],
                "gateway_snr_db_mean": gateway_snr_mean,
                "snr_error_db": fmt_delta(gateway_snr_mean, bucket["expected_snr_db"]),
                "gateway_count": bucket["gateway_count"],
                "gateway_unique_f_cnt": len(set(bucket["gateway_f_cnts"])),
                "pluto_count": bucket["pluto_count"],
                "pluto_rx2_during_ul_dbfs_mean": mean(bucket["pluto_rx2_values"]),
                "pluto_path_loss_mid_db_mean": mean(bucket["pluto_path_loss_mid_values"]),
            }
        )

    write_csv(
        OUT_DIR / "static_power_step_analysis.csv",
        rows,
        [
            "test_step",
            "start_s",
            "end_s",
            "relative_path_loss_db",
            "amplitude_scale",
            "expected_rssi_dbm",
            "gateway_rssi_total_dbm_mean",
            "gateway_rssis_dbm_mean",
            "expected_snr_db",
            "gateway_snr_db_mean",
            "snr_error_db",
            "gateway_count",
            "gateway_unique_f_cnt",
            "pluto_count",
            "pluto_rx2_during_ul_dbfs_mean",
            "pluto_path_loss_mid_db_mean",
        ],
    )

    print(f"Wrote {len(rows)} static power step rows.")


if __name__ == "__main__":
    main()
