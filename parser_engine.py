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
        reader = csv.reader(fh)
        header: list[str] | None = None
        rows: list[list[str]] = []
        for row in reader:
            if not row or all(not cell.strip() for cell in row):
                continue
            if header is None:
                header = row
                continue
            n_cols = len(header)
            if len(row) > n_cols:
                row = row[:n_cols]
            elif len(row) < n_cols:
                row = row + [""] * (n_cols - len(row))
            rows.append(row)

    if not header or len(header) < 2 or not rows:
        raise ValueError("No valid rows found in CSV.")

    seen: dict[str, int] = {}
    deduped_header: list[str] = []
    for col in header:
        if col in seen:
            seen[col] += 1
            deduped_header.append(f"{col}.{seen[col]}")
        else:
            seen[col] = 0
            deduped_header.append(col)

    return pd.DataFrame(rows, columns=deduped_header, dtype=str)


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
) -> tuple[list[str], list[float], str]:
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
            span = float(secs[-1] - secs[0]) if len(secs) > 1 else 0.0
            mins, rem = divmod(int(round(max(0.0, span))), 60)
            return raw_times, secs.tolist(), f"{mins:02d}:{rem:02d}"

    elapsed = [float(i) for i in range(n_rows)]
    labels = [f"{int(s) // 60:02d}:{int(s) % 60:02d}" for s in elapsed]
    total_sec = elapsed[-1] if elapsed else 0.0
    mins, rem = divmod(int(round(total_sec)), 60)
    return labels, elapsed, f"{mins:02d}:{rem:02d}"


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
    pwr_k = ("power", "[w]", "charge rate", "battery", "watt")
    mem_k = ("memory", "ram", "vram", "pagefile", "virtual")
    io_k = ("read rate", "write rate", "nvme", "ssd", "disk", "mb/s")

    for col in cols:
        low = col.lower()
        if any(k in low for k in fps_k):
            buckets["FPS_and_Frametime"].append(col)
        elif any(k in low for k in gpu_k) and any(m in low for m in tc_m):
            buckets["GPU_Temps_and_Clocks"].append(col)
        elif any(k in low for k in cpu_k) and any(m in low for m in tc_m):
            buckets["CPU_Temps_and_Clocks"].append(col)
        elif any(k in low for k in pwr_k):
            buckets["System_Power_and_Battery"].append(col)
        elif any(k in low for k in mem_k):
            buckets["Memory_and_VRAM"].append(col)
        elif any(k in low for k in io_k):
            buckets["Storage_Throughput"].append(col)

    groups = [
        (sanitize_name(k), v[:6]) for k, v in buckets.items() if v
    ]
    if triggered_alerts:
        groups.append(("Alert_Flags", triggered_alerts[:6]))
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

    t_labels, elapsed, duration = _extract_timestamps_and_elapsed(raw_df)

    meta_cols = {"date", "time"}
    numeric_cols: dict[str, pd.Series] = {}
    flag_cols: set[str] = set()

    for col in raw_df.columns:
        if col.strip().lower() in meta_cols or col.startswith("Unnamed:"):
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
