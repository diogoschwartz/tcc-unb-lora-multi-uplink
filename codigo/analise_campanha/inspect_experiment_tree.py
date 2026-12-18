#!/usr/bin/env python3
"""Inventory campaign files, CSV schemas, JSON metadata and row counts."""

from __future__ import annotations

import csv
import json
from collections import Counter, defaultdict
from pathlib import Path
import os
from typing import Any


ROOT = Path(os.environ.get("TCC_CAMPAIGN_ROOT", Path(__file__).resolve().parents[2] / "dados/brutos/campanha_hil_2026-10")).expanduser().resolve()
OUT_DIR = ROOT / "analysis_outputs"


def rel(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def is_within(path: Path, parent: Path) -> bool:
    try:
        path.relative_to(parent)
    except ValueError:
        return False
    return True


def count_data_rows(path: Path) -> int:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle)
        try:
            next(reader)
        except StopIteration:
            return 0
        return sum(1 for _ in reader)


def read_header(path: Path) -> list[str]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle)
        return next(reader, [])


def json_get(data: dict[str, Any], dotted_key: str) -> Any:
    current: Any = data
    for part in dotted_key.split("."):
        if not isinstance(current, dict):
            return None
        current = current.get(part)
    return current


def classify_csv(path: Path) -> str:
    name = path.name
    parent = path.parent.name
    if parent == "alphacrux_channel_results":
        if name.startswith("pass_"):
            return "channel_profile"
        return "channel_summary"
    if name.endswith("_pluto.csv"):
        return "relay_pluto"
    if name.endswith("_pacotes.csv"):
        return "relay_packets"
    if name.endswith("_historico_rx.csv"):
        return "rx_history"
    if name.endswith("_recebidos_rx2.csv"):
        return "rx2_received"
    if name.startswith("doppler_teste"):
        return "network_uplinks"
    if name == "T03_perda_estatica_planejada.csv":
        return "planned_static_loss"
    return "other"


def write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    all_paths = sorted(
        p
        for p in ROOT.rglob("*")
        if p.name != ".DS_Store" and not is_within(p, OUT_DIR)
    )
    file_paths = [p for p in all_paths if p.is_file()]
    dir_paths = [p for p in all_paths if p.is_dir()]
    csv_paths = sorted(p for p in ROOT.rglob("*.csv") if not is_within(p, OUT_DIR))
    json_paths = sorted(p for p in ROOT.rglob("*.json") if not is_within(p, OUT_DIR))

    manifest_rows = []
    for path in file_paths:
        manifest_rows.append(
            {
                "path": rel(path),
                "parent_dir": rel(path.parent) if path.parent != ROOT else ".",
                "extension": path.suffix.lower(),
                "bytes": path.stat().st_size,
            }
        )
    write_csv(
        OUT_DIR / "file_manifest.csv",
        manifest_rows,
        ["path", "parent_dir", "extension", "bytes"],
    )

    csv_schema_rows = []
    for path in csv_paths:
        header = read_header(path)
        csv_schema_rows.append(
            {
                "path": rel(path),
                "csv_kind": classify_csv(path),
                "data_rows": count_data_rows(path),
                "column_count": len(header),
                "columns": "|".join(header),
            }
        )
    write_csv(
        OUT_DIR / "csv_schema_inventory.csv",
        csv_schema_rows,
        ["path", "csv_kind", "data_rows", "column_count", "columns"],
    )

    json_rows = []
    json_keys = [
        "experiment_id",
        "relay.center_hz",
        "relay.sf",
        "relay.bw_hz",
        "relay.tx_gain_up",
        "relay.tx_gain_dn",
        "csv.direction",
        "csv.power_mode",
        "csv.name",
        "power.power_mode",
        "doppler.kind",
    ]
    for path in json_paths:
        with path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
        row = {"path": rel(path)}
        row.update({key.replace(".", "_"): json_get(data, key) for key in json_keys})
        json_rows.append(row)
    write_csv(
        OUT_DIR / "json_config_summary.csv",
        json_rows,
        ["path"] + [key.replace(".", "_") for key in json_keys],
    )

    dir_rows = []
    files_by_dir = Counter(rel(path.parent) if path.parent != ROOT else "." for path in file_paths)
    csv_by_dir = Counter(rel(path.parent) if path.parent != ROOT else "." for path in csv_paths)
    json_by_dir = Counter(rel(path.parent) if path.parent != ROOT else "." for path in json_paths)
    for path in [ROOT] + dir_paths:
        key = rel(path) if path != ROOT else "."
        dir_rows.append(
            {
                "directory": key,
                "file_count": files_by_dir[key],
                "csv_count": csv_by_dir[key],
                "json_count": json_by_dir[key],
            }
        )
    write_csv(
        OUT_DIR / "directory_inventory.csv",
        dir_rows,
        ["directory", "file_count", "csv_count", "json_count"],
    )

    schema_groups: dict[tuple[str, str], list[str]] = defaultdict(list)
    for row in csv_schema_rows:
        schema_groups[(row["csv_kind"], row["columns"])].append(row["path"])
    schema_group_rows = [
        {
            "csv_kind": kind,
            "file_count": len(paths),
            "columns": columns,
            "example_file": paths[0],
        }
        for (kind, columns), paths in sorted(schema_groups.items())
    ]
    write_csv(
        OUT_DIR / "csv_schema_groups.csv",
        schema_group_rows,
        ["csv_kind", "file_count", "columns", "example_file"],
    )

    summary = {
        "root": str(ROOT),
        "directories": len(dir_paths) + 1,
        "files": len(file_paths),
        "csv_files": len(csv_paths),
        "json_files": len(json_paths),
        "csv_kinds": dict(Counter(row["csv_kind"] for row in csv_schema_rows)),
        "outputs": [
            "file_manifest.csv",
            "directory_inventory.csv",
            "csv_schema_inventory.csv",
            "csv_schema_groups.csv",
            "json_config_summary.csv",
        ],
    }
    with (OUT_DIR / "inspection_summary.json").open("w", encoding="utf-8") as handle:
        json.dump(summary, handle, indent=2, ensure_ascii=False)
        handle.write("\n")

    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
