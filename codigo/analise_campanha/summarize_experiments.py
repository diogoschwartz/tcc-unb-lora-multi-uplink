#!/usr/bin/env python3
"""Summarize each experiment from relay logs, gateway uplinks and configurations."""

from __future__ import annotations

import csv
import json
import math
import re
import statistics
from collections import Counter
from pathlib import Path
import os
from typing import Any


ROOT = Path(os.environ.get("TCC_CAMPAIGN_ROOT", Path(__file__).resolve().parents[2] / "dados/brutos/campanha_hil_2026-10")).expanduser().resolve()
OUT_DIR = ROOT / "analysis_outputs"


def rel(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def read_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def to_float(value: Any) -> float | None:
    if value is None:
        return None
    text = str(value).strip()
    if text == "":
        return None
    try:
        number = float(text)
    except ValueError:
        return None
    if math.isnan(number):
        return None
    return number


def numeric_values(rows: list[dict[str, str]], column: str) -> list[float]:
    values = []
    for row in rows:
        number = to_float(row.get(column))
        if number is not None:
            values.append(number)
    return values


def stat(values: list[float], kind: str) -> str:
    if not values:
        return ""
    if kind == "min":
        value = min(values)
    elif kind == "max":
        value = max(values)
    elif kind == "mean":
        value = statistics.fmean(values)
    elif kind == "median":
        value = statistics.median(values)
    else:
        raise ValueError(kind)
    return f"{value:.3f}"


def unique_join(values: list[Any]) -> str:
    cleaned = sorted({str(value).strip() for value in values if str(value).strip()})
    return "|".join(cleaned)


def extract_first_int(pattern: str, text: str) -> str:
    match = re.search(pattern, text, flags=re.IGNORECASE)
    return match.group(1).lstrip("0") or "0" if match else ""


def classify_folder(directory_name: str) -> str:
    name = directory_name.upper()
    if "ISO" in name:
        return "iso_baseline"
    if "TESTECRECENTEATENUACAO" in name:
        return "attenuation_sweep"
    if "TESTEPERTO25ATENUACAO" in name:
        return "attenuation_near_25"
    if "TESTEPOTDIGITAL" in name:
        return "static_power_steps"
    if "HOPPING" in name:
        return "alphacrux_hopping"
    if "ALPHACRUZ" in name:
        return "alphacrux_fixed"
    return "other"


def first_match(directory: Path, pattern: str) -> Path | None:
    matches = sorted(directory.glob(pattern))
    return matches[0] if matches else None


def write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def summarize_directory(directory: Path) -> tuple[dict[str, Any], list[dict[str, str]]]:
    config_path = first_match(directory, "*_configuracoes.json")
    pluto_path = first_match(directory, "*_pluto.csv")
    packets_path = first_match(directory, "*_pacotes.csv")
    rx_history_path = first_match(directory, "*_historico_rx.csv")
    rx2_path = first_match(directory, "*_recebidos_rx2.csv")
    uplink_path = first_match(directory, "doppler_teste*.csv")

    config = read_json(config_path) if config_path else {}
    pluto = read_csv(pluto_path) if pluto_path else []
    packets = read_csv(packets_path) if packets_path else []
    rx_history = read_csv(rx_history_path) if rx_history_path else []
    rx2 = read_csv(rx2_path) if rx2_path else []
    uplinks = read_csv(uplink_path) if uplink_path else []

    packet_class_counts = Counter(row.get("packet_class", "") for row in pluto)
    downlink_counts = Counter(row.get("downlink_state", "") for row in packets)
    uplink_run_labels = [row.get("run_label", "") for row in uplinks]
    uplink_run_doppler_values = [row.get("run_doppler_value", "") for row in uplinks]
    experiment_id = str(config.get("experiment_id", ""))

    anomaly_rows = []
    labels = sorted({label for label in uplink_run_labels if label})
    if experiment_id and labels and experiment_id not in labels:
        anomaly_rows.append(
            {
                "directory": directory.name,
                "severity": "warning",
                "check": "uplink_run_label_mismatch",
                "details": f"config experiment_id={experiment_id}; uplink run_label(s)={unique_join(labels)}",
            }
        )

    csv_name = str(config.get("csv", {}).get("name", "") or "")
    directory_pass = extract_first_int(r"ALPHACRUZ(\d+)", directory.name)
    experiment_pass = extract_first_int(r"ALPHACX(\d+)", experiment_id)
    csv_pass = extract_first_int(r"pass_(\d+)_channel", csv_name)

    if directory_pass and experiment_pass and directory_pass != experiment_pass:
        anomaly_rows.append(
            {
                "directory": directory.name,
                "severity": "warning",
                "check": "directory_number_mismatch",
                "details": f"directory ALPHACRUZ={directory_pass}; experiment_id AlPHACX={experiment_pass}",
            }
        )

    if experiment_pass and csv_pass and experiment_pass != csv_pass:
        anomaly_rows.append(
            {
                "directory": directory.name,
                "severity": "warning",
                "check": "configured_pass_number_mismatch",
                "details": f"experiment_id AlPHACX={experiment_pass}; csv_name pass={csv_pass}",
            }
        )

    if csv_name and not (ROOT / "alphacrux_channel_results" / csv_name).exists() and csv_name != "T03_perda_estatica_planejada.csv":
        anomaly_rows.append(
            {
                "directory": directory.name,
                "severity": "warning",
                "check": "configured_channel_file_missing",
                "details": csv_name,
            }
        )

    if packets and len(pluto) != len(packets):
        anomaly_rows.append(
            {
                "directory": directory.name,
                "severity": "info",
                "check": "pluto_packets_count_differs_from_pacotes",
                "details": f"pluto={len(pluto)}; pacotes={len(packets)}",
            }
        )

    rx2_data_rows = [row for row in rx2 if any(str(value).strip() for value in row.values())]
    if rx2_data_rows:
        anomaly_rows.append(
            {
                "directory": directory.name,
                "severity": "info",
                "check": "rx2_received_rows_present",
                "details": f"rows={len(rx2_data_rows)}",
            }
        )

    run_doppler_values = [to_float(value) for value in uplink_run_doppler_values]
    numeric_dopplers = [value for value in run_doppler_values if value is not None]
    if numeric_dopplers and max(abs(value) for value in numeric_dopplers) > 1000:
        anomaly_rows.append(
            {
                "directory": directory.name,
                "severity": "warning",
                "check": "large_run_doppler_value",
                "details": unique_join(uplink_run_doppler_values),
            }
        )

    folder_pass_id = extract_first_int(r"ALPHACRUZ(\d+)", directory.name)
    summary = {
        "directory": directory.name,
        "folder_experiment": directory.name.removeprefix("Dia03_"),
        "folder_family": classify_folder(directory.name),
        "folder_pass_id": folder_pass_id,
        "is_hopping": "yes" if "HOPPING" in directory.name.upper() else "no",
        "is_repeat": "yes" if re.search(r"-\d+", directory.name) else "no",
        "experiment_id": experiment_id,
        "config_csv_name": csv_name,
        "csv_direction": config.get("csv", {}).get("direction", ""),
        "power_mode": config.get("power", {}).get("power_mode", ""),
        "tx_gain_up": config.get("relay", {}).get("tx_gain_up", ""),
        "tx_gain_dn": config.get("relay", {}).get("tx_gain_dn", ""),
        "pluto_events": len(pluto),
        "pluto_join_events": packet_class_counts.get("join", 0),
        "pluto_data_events": packet_class_counts.get("data", 0),
        "relay_tx_ok_events": sum(1 for row in pluto if str(row.get("relay_tx_ok", "")).strip() == "1"),
        "pacotes_rows": len(packets),
        "downlink_states": ";".join(f"{key}:{value}" for key, value in sorted(downlink_counts.items()) if key),
        "rx_history_rows": len(rx_history),
        "rx2_received_rows": len(rx2_data_rows),
        "gateway_uplinks": len(uplinks),
        "gateway_unique_f_cnt": len({row.get("f_cnt", "") for row in uplinks if row.get("f_cnt", "")}),
        "gateway_repeats": sum(1 for row in uplinks if row.get("is_repeat", "").lower() == "true"),
        "uplink_run_labels": unique_join(uplink_run_labels),
        "uplink_run_doppler_values": unique_join(uplink_run_doppler_values),
        "rssi_dbm_mean": stat(numeric_values(uplinks, "rssi_dbm"), "mean"),
        "rssi_dbm_min": stat(numeric_values(uplinks, "rssi_dbm"), "min"),
        "rssi_dbm_max": stat(numeric_values(uplinks, "rssi_dbm"), "max"),
        "snr_db_mean": stat(numeric_values(uplinks, "snr_db"), "mean"),
        "snr_db_min": stat(numeric_values(uplinks, "snr_db"), "min"),
        "snr_db_max": stat(numeric_values(uplinks, "snr_db"), "max"),
        "foff_hz_mean": stat(numeric_values(uplinks, "foff_hz"), "mean"),
        "rx_peak_dbfs_mean": stat(numeric_values(pluto, "rx_peak_dbfs"), "mean"),
        "rx2_during_ul_dbfs_mean": stat(numeric_values(pluto, "rx2_during_ul_dbfs"), "mean"),
        "predicted_prx_mid_dbm_mean": stat(numeric_values(pluto, "predicted_prx_mid_dbm"), "mean"),
        "path_loss_mid_db_mean": stat(numeric_values(pluto, "path_loss_mid_db"), "mean"),
        "doppler_mid_hz_min": stat(numeric_values(pluto, "doppler_mid_hz"), "min"),
        "doppler_mid_hz_max": stat(numeric_values(pluto, "doppler_mid_hz"), "max"),
    }
    return summary, anomaly_rows


def main() -> None:
    experiment_dirs = sorted(path for path in ROOT.iterdir() if path.is_dir() and first_match(path, "*_configuracoes.json"))
    summary_rows = []
    anomaly_rows = []
    for directory in experiment_dirs:
        summary, anomalies = summarize_directory(directory)
        summary_rows.append(summary)
        anomaly_rows.extend(anomalies)

    summary_fields = [
        "directory",
        "folder_experiment",
        "folder_family",
        "folder_pass_id",
        "is_hopping",
        "is_repeat",
        "experiment_id",
        "config_csv_name",
        "csv_direction",
        "power_mode",
        "tx_gain_up",
        "tx_gain_dn",
        "pluto_events",
        "pluto_join_events",
        "pluto_data_events",
        "relay_tx_ok_events",
        "pacotes_rows",
        "downlink_states",
        "rx_history_rows",
        "rx2_received_rows",
        "gateway_uplinks",
        "gateway_unique_f_cnt",
        "gateway_repeats",
        "uplink_run_labels",
        "uplink_run_doppler_values",
        "rssi_dbm_mean",
        "rssi_dbm_min",
        "rssi_dbm_max",
        "snr_db_mean",
        "snr_db_min",
        "snr_db_max",
        "foff_hz_mean",
        "rx_peak_dbfs_mean",
        "rx2_during_ul_dbfs_mean",
        "predicted_prx_mid_dbm_mean",
        "path_loss_mid_db_mean",
        "doppler_mid_hz_min",
        "doppler_mid_hz_max",
    ]
    write_csv(OUT_DIR / "experiment_summary.csv", summary_rows, summary_fields)
    write_csv(OUT_DIR / "experiment_anomalies.csv", anomaly_rows, ["directory", "severity", "check", "details"])

    markdown_lines = [
        "# Dia03 Experiment Summary",
        "",
        f"- Experiment directories: {len(summary_rows)}",
        f"- Total Pluto events: {sum(int(row['pluto_events']) for row in summary_rows)}",
        f"- Total gateway uplinks: {sum(int(row['gateway_uplinks']) for row in summary_rows)}",
        f"- Anomalies flagged: {len(anomaly_rows)}",
        "",
        "## Generated Files",
        "",
        "- `experiment_summary.csv`",
        "- `experiment_anomalies.csv`",
        "",
        "## Notes",
        "",
        "- `recebidos_rx2` files are mostly header-only; non-empty rows are flagged.",
        "- Downlink states are counted from `*_pacotes.csv`.",
        "- Gateway RSSI/SNR metrics come from `doppler_teste*.csv` files.",
    ]
    (OUT_DIR / "experiment_summary.md").write_text("\n".join(markdown_lines) + "\n", encoding="utf-8")

    print(f"Wrote {len(summary_rows)} summaries and {len(anomaly_rows)} anomaly rows to {rel(OUT_DIR)}")


if __name__ == "__main__":
    main()
