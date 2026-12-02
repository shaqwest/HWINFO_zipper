from __future__ import annotations

import csv
import os
import re
from pathlib import Path

import numpy as np
import pandas as pd


def sanitize_name(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9]+", "_", str(name)).strip("_")
    return cleaned or "Sensor"


def _read_ragged_csv(filepath: str, encoding: str) -> pd.DataFrame:
    with open(filepath, "r", encoding=encoding, newline="") as fh:
        rows = [
            row
            for row in csv.reader(fh)
            if row and any(cell.strip() for cell in row)
        ]

    if len(rows) < 2 or len(rows[0]) < 2:
        raise ValueError("No valid rows found in CSV.")

    # HWiNFO64 appends a repeated header row near EOF that includes any
    # sensors added dynamically mid-session; prefer the widest header row.
    first_hdr = rows[0]
    header = first_hdr
    for row in rows[1:]:
        if (
            len(row) > len(header)
            and row[0].strip().lower() == first_hdr[0].strip().lower()
            and row[1].strip().lower() == first_hdr[1].strip().lower()
        ):
            header = row

    n_cols = len(header)
    data_rows: list[list[str]] = []
    for row in rows[1:]:
        if len(row) > n_cols:
            row = row[:n_cols]
        elif len(row) < n_cols:
            if header[-1].strip() == "" and row and row[-1].strip() == "":
                row = row[:-1] + [""] * (n_cols - len(row)) + [row[-1]]
            else:
                row = row + [""] * (n_cols - len(row))
        data_rows.append(row)

    seen: dict[str, int] = {}
    deduped_header: list[str] = []
    for idx, col in enumerate(header):
        name = col.strip()
        if not name:
            deduped_header.append(f"Unnamed: {idx}")
            continue
        if name in seen:
            seen[name] += 1
            deduped_header.append(f"{name}.{seen[name]}")
        else:
            seen[name] = 0
            deduped_header.append(name)

    return pd.DataFrame(data_rows, columns=deduped_header, dtype=str)


def _read_raw_csv(filepath: str) -> pd.DataFrame:
    path = Path(filepath)
    if not path.is_file() or path.stat().st_size == 0:
        raise ValueError("CSV file is missing or empty.")

    raw_bytes = path.read_bytes()
    if b"\x00" in raw_bytes[:4096]:
        raise ValueError("Binary or corrupt file detected.")

    last_err: Exception | None = None
    for enc in ("utf-8-sig", "cp1252", "latin1"):
        try:
            df = pd.read_csv(
                filepath, encoding=enc, dtype=str, low_memory=False
            )
            if not df.empty and len(df.columns) >= 2:
                return df
        except pd.errors.ParserError:
            try:
                df = _read_ragged_csv(filepath, enc)
                if not df.empty and len(df.columns) >= 2:
                    return df
            except Exception as exc:
                last_err = exc
        except Exception as exc:
            last_err = exc
    raise ValueError(f"Unable to parse CSV structure: {last_err}")


def _extract_timestamps_and_elapsed(
    df: pd.DataFrame,
) -> tuple[list[str], list[float]]:
    cols = df.columns
    time_col = next((c for c in cols if c.strip().lower() == "time"), None)
    date_col = next((c for c in cols if c.strip().lower() == "date"), None)

    n_rows = len(df)
    if time_col is not None:
        t_ser = df[time_col].fillna("").astype(str).str.strip()
        raw_times = t_ser.tolist()
        if date_col is not None:
            d_ser = df[date_col].fillna("").astype(str).str.strip()
            dt_input = (d_ser + " " + t_ser).str.strip()
            dayfirst = bool(d_ser.str.match(r"^\d{1,2}\.\d{1,2}\.\d{4}$").any())
        else:
            dt_input = t_ser
            dayfirst = False

        parsed = pd.to_datetime(
            dt_input, format="mixed", dayfirst=dayfirst, errors="coerce"
        )
        if parsed.notna().sum() >= max(1, n_rows // 2):
            base_ts = parsed.dropna().iloc[0]
            secs = (parsed - base_ts).dt.total_seconds().to_numpy(float)
            if date_col is None:
                for i in range(1, len(secs)):
                    if secs[i] < secs[i - 1]:
                        secs[i:] += 86400.0
            secs = np.nan_to_num(secs, nan=0.0)
            return raw_times, secs.tolist()

    elapsed = [float(i) for i in range(n_rows)]
    labels = [f"{int(s) // 60:02d}:{int(s) % 60:02d}" for s in elapsed]
    return labels, elapsed


def _select_top_sensors(
    numeric_df: pd.DataFrame,
    candidates: list[str],
    priority_rules: list[tuple[str, ...]],
    limit: int = 6,
) -> list[str]:
    if not candidates:
        return []

    varying = [c for c in candidates if numeric_df[c].dropna().nunique() > 1]
    pool = varying if varying else candidates

    def _score(col: str) -> tuple[int, int, float]:
        low = col.lower()
        rank = len(priority_rules)
        for idx, keywords in enumerate(priority_rules):
            if all(k in low for k in keywords):
                rank = idx
                break
        is_per_core = 1 if re.search(r"\bcore\s*\d+\b", low) else 0
        vals = numeric_df[col].dropna().to_numpy(dtype=float)
        span = float(vals.max() - vals.min()) if len(vals) else 0.0
        return (rank, is_per_core, -span)

    return sorted(pool, key=_score)[:limit]


def _build_plot_groups(
    numeric_df: pd.DataFrame,
    triggered_alerts: list[str],
    all_sensors: bool,
) -> list[tuple[str, list[str]]]:
    cols = list(numeric_df.columns)
    if all_sensors:
        varying = [c for c in cols if numeric_df[c].dropna().nunique() > 1]
        active = varying if varying else cols
        return [
            (f"Sensors_Group_{i // 4 + 1:02d}", active[i : i + 4])
            for i in range(0, len(active), 4)
        ]

    buckets: dict[str, list[str]] = {
        "FPS_and_Frametime": [],
        "CPU_Temps_and_Clocks": [],
        "GPU_Temps_and_Clocks": [],
        "System_Power_and_Battery": [],
        "Memory_and_VRAM": [],
        "Storage_Throughput": [],
    }

    fps_k = ("fps", "frame time", "frametime", "frame rate", "presentmon")
    gpu_k = ("gpu", "hot spot", "hotspot", "shader", "graphics")
    cpu_k = ("cpu", "core", "tctl", "tdie", "ccd", "apu")
    tc_m = ("°c", "[c]", "temp", "mhz", "clock", "effective")
    pwr_k = ("power", "[w]", "charge rate", "battery", "watt", "stapm")
    mem_k = ("memory", "ram", "vram", "pagefile", "virtual")
    io_k = ("read rate", "write rate", "nvme", "ssd", "disk", "mb/s")

    for col in cols:
        low = col.lower()
        if any(k in low for k in fps_k):
            buckets["FPS_and_Frametime"].append(col)
        elif (
            any(k in low for k in gpu_k)
            and any(m in low for m in tc_m)
            and "memory" not in low
        ):
            buckets["GPU_Temps_and_Clocks"].append(col)
        elif any(k in low for k in cpu_k) and any(m in low for m in tc_m):
            buckets["CPU_Temps_and_Clocks"].append(col)
        elif any(k in low for k in pwr_k):
            buckets["System_Power_and_Battery"].append(col)
        elif any(k in low for k in mem_k):
            buckets["Memory_and_VRAM"].append(col)
        elif any(k in low for k in io_k):
            buckets["Storage_Throughput"].append(col)

    priorities: dict[str, list[tuple[str, ...]]] = {
        "FPS_and_Frametime": [
            ("framerate presented (avg)",),
            ("framerate presented (1% low)",),
            ("frame time presented (avg)",),
            ("frame time displayed (1% high)",),
            ("framerate displayed (avg)",),
            ("framerate",),
        ],
        "CPU_Temps_and_Clocks": [
            ("tctl",),
            ("core temperatures (avg)",),
            ("core clocks (avg)",),
            ("core effective clocks (avg)",),
            ("cpu core", "°c"),
            ("cpu", "temp"),
        ],
        "GPU_Temps_and_Clocks": [
            ("gpu temperature",),
            ("gpu hot spot",),
            ("gpu effective clock",),
            ("gpu clock", "mhz"),
            ("gpu core clock",),
            ("gpu", "temp"),
        ],
        "System_Power_and_Battery": [
            ("cpu package power",),
            ("gpu power",),
            ("apu stapm", "[w]"),
            ("charge rate",),
            ("battery voltage",),
            ("total system power",),
        ],
        "Memory_and_VRAM": [
            ("gpu memory allocated",),
            ("gpu memory usage", "[%]"),
            ("physical memory used",),
            ("physical memory load",),
            ("virtual memory committed",),
            ("gpu d3d memory dedicated",),
        ],
        "Storage_Throughput": [
            ("read rate",),
            ("write rate",),
        ],
    }

    groups: list[tuple[str, list[str]]] = []
    for k, v in buckets.items():
        if not v:
            continue
        selected = _select_top_sensors(
            numeric_df, v, priorities.get(k, []), limit=6
        )
        if selected:
            groups.append((sanitize_name(k), selected))

    if triggered_alerts:
        varying_alerts = [
            c for c in triggered_alerts if numeric_df[c].dropna().nunique() > 1
        ]
        groups.append(("Alert_Flags", (varying_alerts or triggered_alerts)[:6]))
    if not groups:
        groups.append(("General_Sensors", cols[:6]))
    return groups


def parse_hwinfo_csv(filepath: str, all_sensors: bool = False) -> dict:
    raw_df = _read_raw_csv(filepath)
    raw_df.columns = [str(c).strip() for c in raw_df.columns]
    raw_df = raw_df.dropna(axis=1, how="all").dropna(axis=0, how="all")

    if raw_df.empty:
        raise ValueError("No valid HWiNFO64 numeric sensor data found.")

    matches = pd.Series(0, index=raw_df.index)
    for col in raw_df.columns[: min(10, len(raw_df.columns))]:
        matches += (raw_df[col].astype(str).str.strip() == col).astype(int)
    raw_df = raw_df.loc[matches < 2].reset_index(drop=True)

    if raw_df.empty:
        raise ValueError("No data rows remaining after header cleanup.")

    t_labels, elapsed = _extract_timestamps_and_elapsed(raw_df)

    meta_cols = {"date", "time"}
    numeric_cols: dict[str, pd.Series] = {}
    flag_cols: set[str] = set()

    for col in raw_df.columns:
        if not col or col.strip().lower() in meta_cols or col.startswith("Unnamed:"):
            continue

        s_str = raw_df[col].astype(str).str.strip()
        lower = s_str.str.lower()
        if lower.isin(["yes", "no"]).any():
            flag_cols.add(col)
            s_str = s_str.mask(lower == "yes", "1.0")
            s_str = s_str.mask(lower == "no", "0.0")

        s_norm = s_str.str.replace(
            r"^(-?\d+),(\d+)$", r"\1.\2", regex=True
        )
        num = pd.to_numeric(s_norm, errors="coerce")

        if num.notna().any():
            numeric_cols[col] = num
            low_col = col.lower()
            uniq = set(num.dropna().unique())
            is_limit = any(
                k in low_col for k in ("throttl", "limit", "prochot")
            )
            if "whea" in low_col or (is_limit and uniq.issubset({0.0, 1.0})):
                flag_cols.add(col)

    if not numeric_cols:
        raise ValueError("No valid HWiNFO64 numeric sensor data found.")

    numeric_df = pd.DataFrame(numeric_cols)
    mask = numeric_df.notna().any(axis=1)
    numeric_df = numeric_df.loc[mask].reset_index(drop=True)
    elapsed = [elapsed[i] for i, ok in enumerate(mask) if ok]
    t_labels = [t_labels[i] for i, ok in enumerate(mask) if ok]

    if numeric_df.empty:
        raise ValueError("No valid HWiNFO64 numeric sensor rows found.")

    span = float(elapsed[-1] - elapsed[0]) if len(elapsed) > 1 else 0.0
    mins, rem = divmod(int(round(max(0.0, span))), 60)
    duration = f"{mins:02d}:{rem:02d}"

    alert_lines: list[str] = []
    triggered_alerts: list[str] = []
    for col in numeric_df.columns:
        if col in flag_cols:
            hits = numeric_df.index[
                numeric_df[col].fillna(0.0) > 0.0
            ].tolist()
            if hits:
                triggered_alerts.append(col)
                ts = t_labels[hits[0]] if hits[0] < len(t_labels) else "00:00"
                msg = (
                    f"  [!] {col}: {len(hits)} samples triggered "
                    f"(first seen @ {ts})"
                )
                alert_lines.append(msg)

    hdr_cols = (
        f"{'Sensor':<42} {'Min':>8} {'Avg':>8} "
        f"{'Max':>8} {'1% Low':>8} {'99th%':>8}"
    )
    lines = [
        f"HWiNFO64 Telemetry Summary: {os.path.basename(filepath)}",
        f"Total Samples: {len(numeric_df)} | Logging Duration: {duration}",
        "=" * 88,
        "ANOMALY & LIMIT ALERTS",
        *(alert_lines if alert_lines else ["  None detected"]),
        "=" * 88,
        hdr_cols,
        "-" * 88,
    ]

    for col in numeric_df.columns:
        vals = numeric_df[col].dropna().to_numpy(dtype=float)
        if len(vals) == 0:
            continue
        p01, p99 = np.percentile(vals, [1, 99])
        lbl = col[:40] + ".." if len(col) > 42 else col
        row_txt = (
            f"{lbl:<42} {vals.min():>8.2f} {vals.mean():>8.2f} "
            f"{vals.max():>8.2f} {p01:>8.2f} {p99:>8.2f}"
        )
        lines.append(row_txt)

    plot_groups = _build_plot_groups(
        numeric_df, triggered_alerts, all_sensors=all_sensors
    )

    return {
        "filepath": filepath,
        "df": numeric_df,
        "elapsed_seconds": elapsed,
        "total_samples": len(numeric_df),
        "duration_mmss": duration,
        "triggered_alerts": triggered_alerts,
        "summary_txt": "\n".join(lines) + "\n",
        "plot_groups": plot_groups,
    }
