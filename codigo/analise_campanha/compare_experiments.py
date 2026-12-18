#!/usr/bin/env python3
"""Compare experiment summaries using folder names as experiment identifiers."""

from __future__ import annotations

import csv
import math
from collections import defaultdict
from pathlib import Path
import os
from typing import Any


ROOT = Path(os.environ.get("TCC_CAMPAIGN_ROOT", Path(__file__).resolve().parents[2] / "dados/brutos/campanha_hil_2026-10")).expanduser().resolve()
OUT_DIR = ROOT / "analysis_outputs"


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
        number = float(text)
    except ValueError:
        return None
    return None if math.isnan(number) else number


def fmt(value: float | None, digits: int = 3) -> str:
    return "" if value is None else f"{value:.{digits}f}"


def pct(numerator: float | None, denominator: float | None) -> float | None:
    if numerator is None or denominator is None or denominator == 0:
        return None
    return 100.0 * numerator / denominator


def build_comparison_rows() -> list[dict[str, Any]]:
    experiments = read_csv(OUT_DIR / "experiment_summary.csv")
    channel_rows = read_csv(ROOT / "alphacrux_channel_results" / "channel_passes_summary.csv")
    channel_by_pass = {str(int(float(row["pass_id"]))): row for row in channel_rows}

    rows = []
    for exp in experiments:
        folder_pass_id = exp["folder_pass_id"]
        channel = channel_by_pass.get(folder_pass_id, {})
        pluto_events = f(exp["pluto_events"])
        gateway_uplinks = f(exp["gateway_uplinks"])
        pacotes_rows = f(exp["pacotes_rows"])
        relay_tx_ok = f(exp["relay_tx_ok_events"])
        timeout_count = 0.0
        pending_count = 0.0
        for item in exp["downlink_states"].split(";"):
            if not item or ":" not in item:
                continue
            key, value = item.split(":", 1)
            if key == "timeout":
                timeout_count = f(value) or 0.0
            if key == "pending":
                pending_count = f(value) or 0.0

        row = {
            "folder_experiment": exp["folder_experiment"],
            "folder_family": exp["folder_family"],
            "folder_pass_id": folder_pass_id,
            "is_hopping": exp["is_hopping"],
            "is_repeat": exp["is_repeat"],
            "gateway_uplinks": exp["gateway_uplinks"],
            "pluto_events": exp["pluto_events"],
            "gateway_per_pluto_pct": fmt(pct(gateway_uplinks, pluto_events)),
            "relay_tx_ok_pct": fmt(pct(relay_tx_ok, pluto_events)),
            "downlink_timeout_pct": fmt(pct(timeout_count, pacotes_rows)),
            "downlink_pending_pct": fmt(pct(pending_count, pacotes_rows)),
            "rssi_dbm_mean": exp["rssi_dbm_mean"],
            "snr_db_mean": exp["snr_db_mean"],
            "foff_hz_mean": exp["foff_hz_mean"],
            "rx2_during_ul_dbfs_mean": exp["rx2_during_ul_dbfs_mean"],
            "predicted_prx_mid_dbm_mean": exp["predicted_prx_mid_dbm_mean"],
            "path_loss_mid_db_mean": exp["path_loss_mid_db_mean"],
            "channel_max_elevation_deg": channel.get("max_elevation_deg", ""),
            "channel_relative_path_loss_max_db": channel.get("relative_path_loss_max_db", ""),
            "channel_amplitude_scale_min": channel.get("amplitude_scale_min", ""),
            "channel_max_abs_doppler_hz": channel.get("max_abs_doppler_hz", ""),
            "channel_max_abs_doppler_rate_hz_s": channel.get("max_abs_doppler_rate_hz_s", ""),
            "channel_delta_f_packet_sf12_max_hz": channel.get("delta_f_packet_sf12_max_hz", ""),
            "canonical_note": "folder_name_used_for_pass" if folder_pass_id else "non_alphacrux_or_no_pass",
        }
        rows.append(row)
    return rows


def grouped_means(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        groups[row["folder_family"]].append(row)

    output = []
    for family, family_rows in sorted(groups.items()):
        def mean(column: str) -> str:
            values = [f(row.get(column, "")) for row in family_rows]
            clean = [value for value in values if value is not None]
            return fmt(sum(clean) / len(clean)) if clean else ""

        output.append(
            {
                "folder_family": family,
                "experiments": len(family_rows),
                "gateway_uplinks_total": int(sum(f(row["gateway_uplinks"]) or 0 for row in family_rows)),
                "pluto_events_total": int(sum(f(row["pluto_events"]) or 0 for row in family_rows)),
                "gateway_per_pluto_pct_mean": mean("gateway_per_pluto_pct"),
                "rssi_dbm_mean_of_means": mean("rssi_dbm_mean"),
                "snr_db_mean_of_means": mean("snr_db_mean"),
                "downlink_timeout_pct_mean": mean("downlink_timeout_pct"),
            }
        )
    return output


def pairwise_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_pass: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        if row["folder_pass_id"]:
            by_pass[row["folder_pass_id"]].append(row)

    output = []
    for pass_id, pass_rows in sorted(by_pass.items(), key=lambda item: int(item[0])):
        if len(pass_rows) < 2:
            continue
        baseline = sorted(pass_rows, key=lambda row: (row["is_hopping"] == "yes", row["folder_experiment"]))[0]
        for other in pass_rows:
            if other is baseline:
                continue
            output.append(
                {
                    "folder_pass_id": pass_id,
                    "baseline_experiment": baseline["folder_experiment"],
                    "comparison_experiment": other["folder_experiment"],
                    "delta_gateway_per_pluto_pct": fmt((f(other["gateway_per_pluto_pct"]) or 0) - (f(baseline["gateway_per_pluto_pct"]) or 0)),
                    "delta_rssi_db": fmt((f(other["rssi_dbm_mean"]) or 0) - (f(baseline["rssi_dbm_mean"]) or 0)),
                    "delta_snr_db": fmt((f(other["snr_db_mean"]) or 0) - (f(baseline["snr_db_mean"]) or 0)),
                    "delta_timeout_pct": fmt((f(other["downlink_timeout_pct"]) or 0) - (f(baseline["downlink_timeout_pct"]) or 0)),
                }
            )
    return output


def write_markdown(rows: list[dict[str, Any]], grouped: list[dict[str, Any]], pairwise: list[dict[str, Any]]) -> None:
    best_gateway = sorted(rows, key=lambda row: f(row["gateway_per_pluto_pct"]) or -1, reverse=True)[:5]
    best_snr = sorted(rows, key=lambda row: f(row["snr_db_mean"]) or -999, reverse=True)[:5]
    worst_snr = sorted(rows, key=lambda row: f(row["snr_db_mean"]) or 999)[:5]

    lines = [
        "# Analise Comparativa Dia03",
        "",
        "Regra aplicada: quando nome da pasta, IDs internos ou nomes de CSV nao batem, o nome da pasta foi usado como identidade canonica do experimento.",
        "",
        "## Totais por familia",
        "",
        "| familia | n | uplinks gateway | eventos pluto | gateway/pluto % medio | RSSI medio | SNR medio | timeout downlink % medio |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in grouped:
        lines.append(
            f"| {row['folder_family']} | {row['experiments']} | {row['gateway_uplinks_total']} | {row['pluto_events_total']} | "
            f"{row['gateway_per_pluto_pct_mean']} | {row['rssi_dbm_mean_of_means']} | {row['snr_db_mean_of_means']} | {row['downlink_timeout_pct_mean']} |"
        )

    lines.extend(["", "## Top gateway/pluto", ""])
    for row in best_gateway:
        lines.append(
            f"- {row['folder_experiment']}: {row['gateway_per_pluto_pct']}% ({row['gateway_uplinks']}/{row['pluto_events']}), "
            f"SNR medio {row['snr_db_mean']} dB"
        )

    lines.extend(["", "## Melhor SNR medio", ""])
    for row in best_snr:
        lines.append(f"- {row['folder_experiment']}: SNR {row['snr_db_mean']} dB, RSSI {row['rssi_dbm_mean']} dBm")

    lines.extend(["", "## Pior SNR medio", ""])
    for row in worst_snr:
        lines.append(f"- {row['folder_experiment']}: SNR {row['snr_db_mean']} dB, RSSI {row['rssi_dbm_mean']} dBm")

    if pairwise:
        lines.extend(["", "## Comparacoes dentro da mesma passagem canonica", ""])
        for row in pairwise:
            lines.append(
                f"- Pass {row['folder_pass_id']}: {row['comparison_experiment']} vs {row['baseline_experiment']} -> "
                f"delta gateway/pluto {row['delta_gateway_per_pluto_pct']} pp, "
                f"delta RSSI {row['delta_rssi_db']} dB, delta SNR {row['delta_snr_db']} dB."
            )

    lines.extend(
        [
            "",
            "## Observacoes de interpretacao",
            "",
            "- `gateway_per_pluto_pct` nao e necessariamente PER verdadeiro; e a razao entre uplinks observados no gateway e eventos registrados pelo Pluto.",
            "- O canal associado aos experimentos ALPHACRUZ foi escolhido pelo numero da pasta, nao por `csv.name`, quando havia conflito.",
            "- Downlink aparece majoritariamente como `timeout`, entao a analise principal aqui fica no uplink/RSSI/SNR.",
        ]
    )
    (OUT_DIR / "comparative_analysis.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    rows = build_comparison_rows()
    grouped = grouped_means(rows)
    pairs = pairwise_rows(rows)

    comparison_fields = [
        "folder_experiment",
        "folder_family",
        "folder_pass_id",
        "is_hopping",
        "is_repeat",
        "gateway_uplinks",
        "pluto_events",
        "gateway_per_pluto_pct",
        "relay_tx_ok_pct",
        "downlink_timeout_pct",
        "downlink_pending_pct",
        "rssi_dbm_mean",
        "snr_db_mean",
        "foff_hz_mean",
        "rx2_during_ul_dbfs_mean",
        "predicted_prx_mid_dbm_mean",
        "path_loss_mid_db_mean",
        "channel_max_elevation_deg",
        "channel_relative_path_loss_max_db",
        "channel_amplitude_scale_min",
        "channel_max_abs_doppler_hz",
        "channel_max_abs_doppler_rate_hz_s",
        "channel_delta_f_packet_sf12_max_hz",
        "canonical_note",
    ]
    write_csv(OUT_DIR / "canonical_experiment_comparison.csv", rows, comparison_fields)
    write_csv(
        OUT_DIR / "family_comparison.csv",
        grouped,
        [
            "folder_family",
            "experiments",
            "gateway_uplinks_total",
            "pluto_events_total",
            "gateway_per_pluto_pct_mean",
            "rssi_dbm_mean_of_means",
            "snr_db_mean_of_means",
            "downlink_timeout_pct_mean",
        ],
    )
    write_csv(
        OUT_DIR / "same_pass_comparisons.csv",
        pairs,
        [
            "folder_pass_id",
            "baseline_experiment",
            "comparison_experiment",
            "delta_gateway_per_pluto_pct",
            "delta_rssi_db",
            "delta_snr_db",
            "delta_timeout_pct",
        ],
    )
    write_markdown(rows, grouped, pairs)
    print(f"Wrote {len(rows)} canonical comparison rows, {len(grouped)} family rows, and {len(pairs)} same-pass comparisons.")


if __name__ == "__main__":
    main()
