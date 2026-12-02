# HWiNFO64 CSV to ZIP Converter

An offline Windows desktop utility that batch-converts HWiNFO64 `.csv` telemetry logs into a single flat `.zip` archive containing aligned statistical `.txt` summaries and grouped `.jpeg` time-series charts.

Built to turn raw, high-column HWiNFO64 sensor dumps into compact archives that are easy to compare across runs or upload into a notebook for performance analysis.

---

## Features

| Capability | Details |
| :--- | :--- |
| **Batch Queue & Fault Isolation** | Converts 1 to N `.csv` logs in a background `QThread`. Corrupt or unreadable files are skipped and reported at the end without stopping the batch. |
| **HWiNFO64 CSV Sanitization** | Handles `utf-8-sig`, `cp1252`, and `latin1` encodings, decimal commas, repeated mid-file/EOF headers, device-name footers, and ragged rows when sensors appear mid-session. |
| **Statistical Summaries (`.txt`)** | Outputs Min, Avg, Max, 1% Low, and 99th Percentile for every numeric sensor, plus an anomaly header listing triggered throttling, power/thermal/voltage limits, and WHEA errors with first-seen timestamps. |
| **Smart Grouped Charts (`.jpeg`)** | Groups active, non-constant sensors into up to 7 focused charts (`FPS_and_Frametime`, `CPU_Temps_and_Clocks`, `GPU_Temps_and_Clocks`, `System_Power_and_Battery`, `Memory_and_VRAM`, `Storage_Throughput`, and `Alert_Flags`), prioritizing aggregate and active sensors over per-core noise. |
| **All Active Sensors Mode** | Optional toggle that chunks every varying numeric sensor into 4-row stacked charts. |
| **Flat Deterministic ZIP** | Writes all `.txt` and `.jpeg` files at the archive root with sanitized filenames and automatic duplicate-stem disambiguation. 100% offline. |

---

## Requirements

- Windows 10 / 11
- Python 3.12+
- Packages: `PySide6`, `pandas`, `matplotlib`, `Pillow`

## Setup

```powershell
git clone [https://github.com/shaqwest/HWINFO_zipper.git](https://github.com/shaqwest/HWINFO_zipper.git)
cd HWINFO_zipper
python -m venv .venv
.\.venv\Scripts\pip.exe install PySide6 pandas matplotlib Pillow
```

## Usage

```powershell
.\.venv\Scripts\python.exe main.py
```

1. Click **Upload CSV Logs** and select one or more HWiNFO64 `.csv` files.
2. Leave **Extract All Active Sensors** unchecked for Smart Grouped Mode, or check it to plot every varying sensor.
3. Wait for the queue to complete. Any failed files are listed in a summary dialog before export.
4. Pick a destination in the Save As dialog to save the `.zip` archive.

### Archive Layout

```text
hwinfo_logs_batch.zip
├── run1.txt
├── run1_graph01_FPS_and_Frametime.jpeg
├── run1_graph02_CPU_Temps_and_Clocks.jpeg
├── run1_graph03_GPU_Temps_and_Clocks.jpeg
├── run1_graph04_System_Power_and_Battery.jpeg
├── run1_graph05_Memory_and_VRAM.jpeg
├── run1_graph06_Storage_Throughput.jpeg
└── run1_graph07_Alert_Flags.jpeg
```

---

## Project Layout

| File | Responsibility |
| :--- | :--- |
| `parser_engine.py` | CSV sanitization, ragged-row recovery, timestamp/duration parsing, alert detection, `.txt` summary generation, and sensor grouping. |
| `graph_renderer.py` | Headless Matplotlib (`Agg`) renderer producing dark-themed stacked JPEG charts in memory. |
| `batch_worker.py` | `QThread` queue processor with per-file fault isolation and single-archive temp ZIP creation. |
| `app_ui.py` | PySide6 dark-mode GUI with 3-slot conveyor queue animation, live progress bar, error reporting, and Save As dialog. |
| `main.py` | Application entry point. |
| `test_step1.py` – `test_step4.py` | Unit and offscreen GUI smoke tests. |

## Tests

```powershell
.\.venv\Scripts\python.exe -m unittest discover -p "test_step*.py" -v
```

## Standalone Executable (Optional)

```powershell
.\.venv\Scripts\pip.exe install pyinstaller
.\.venv\Scripts\pyinstaller.exe --noconsole --onefile --name HWiNFO_Zipper main.py
```

The executable is written to `dist\HWiNFO_Zipper.exe`.
