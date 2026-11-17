from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

from PySide6.QtCore import QCoreApplication

from batch_worker import BatchConvertWorker


def _write_csv(path: Path, header: list[str], rows: list[list[str]]) -> None:
    lines = [",".join(header)]
    lines.extend(",".join(str(v) for v in row) for row in rows)
    path.write_text("\r\n".join(lines), encoding="cp1252", newline="")


class TestBatchWorkerStep3(unittest.TestCase):
    CSV_HEADER = [
        "Date",
        "Time",
        "Framerate [FPS]",
        "CPU (Tctl/Tdie) [°C]",
        "GPU Temperature [°C]",
        "CPU Package Power [W]",
        "Thermal Throttling [Yes/No]",
        "TotalHost WHEA Errors",
    ]

    VALID_ROWS = [
        ["17.11.2026", "15:00:00.000", "144.0", "68.5", "61.0", "28.4", "No", "0"],
        ["17.11.2026", "15:00:01.000", "142.5", "72.0", "63.2", "31.0", "Yes", "0"],
        ["17.11.2026", "15:00:02.000", "138.0", "74.1", "64.0", "32.5", "No", "1"],
    ]

    def setUp(self):
        self.app = QCoreApplication.instance() or QCoreApplication([])
        self.temp_dir = tempfile.mkdtemp(prefix="hwinfo_worker_")
        self.csvs: list[Path] = []

        self.valid_a = Path(self.temp_dir) / "valid_a.csv"
        _write_csv(self.valid_a, self.CSV_HEADER, self.VALID_ROWS)
        self.csvs.append(self.valid_a)

        self.broken_mid = Path(self.temp_dir) / "broken_mid.csv"
        _write_csv(
            self.broken_mid,
            self.CSV_HEADER,
            [["17.11.2026", "15:00:00.000", "garbage", "x", "y", "z", "w", "v"]],
        )
        self.csvs.append(self.broken_mid)

        self.valid_b = Path(self.temp_dir) / "valid_b.csv"
        _write_csv(
            self.valid_b,
            self.CSV_HEADER,
            [
                ["17.11.2026", "15:00:00.000", "141.0", "69.0", "62.0", "29.0", "No", "0"],
                ["17.11.2026", "15:00:01.000", "139.5", "71.5", "63.0", "30.0", "No", "0"],
            ],
        )
        self.csvs.append(self.valid_b)

    def tearDown(self):
        for p in self.csvs:
            if p.exists():
                p.unlink()
        if Path(self.temp_dir).exists():
            os.rmdir(self.temp_dir)

    def test_batch_worker_success_fail_counts_and_zip_content(self):
        worker = BatchConvertWorker(
            [str(self.valid_a), str(self.broken_mid), str(self.valid_b)],
            all_sensors=False,
        )
        succeeded: list[str] = []
        failed: list[tuple[str, str]] = []
        progress: list[int] = []
        zip_path = ""

        worker.file_started.connect(
            lambda idx, name: print(f"[file_started] {idx} {name}")
        )
        worker.file_progress.connect(
            lambda idx, pct: progress.append(pct) or print(f"[file_progress] {idx} {pct}")
        )
        worker.file_finished.connect(
            lambda idx, ok, reason: print(
                f"[file_finished] {idx} ok={ok} reason={reason!r}"
            )
        )
        worker.batch_completed.connect(
            lambda zp, succ, fl:
            print(f"[batch_completed] zip={zp!r} succeeded={succ} failed={fl}")
        )

        def on_completed(zp, succ, fl):
            nonlocal zip_path
            zip_path = zp
            succeeded.extend(succ)
            failed.extend(fl)

        worker.batch_completed.connect(on_completed)

        worker.start()
        worker.wait(15000)
        self.app.processEvents()

        self.assertEqual(sorted(succeeded), ["valid_a.csv", "valid_b.csv"])
        self.assertEqual(sorted(f for f, _ in failed), ["broken_mid.csv"])
        self.assertEqual(len(failed), 1)
        self.assertTrue(failed[0][1], "failed reason should be non-empty")
        self.assertEqual(
            failed[0][0], "broken_mid.csv",
            "broken file tuple must carry its basename"
        )
        self.assertTrue(
            any(p == 100 for p in progress),
            f"progress 100 missing: {progress}",
        )

        if zip_path:
            import zipfile

            with zipfile.ZipFile(zip_path) as zf:
                names = zf.namelist()
                self.assertTrue(any(n.endswith(".txt") for n in names))
                self.assertTrue(any(n.endswith(".jpeg") for n in names))
                self.assertTrue(
                    all(not n.startswith("./") and "/" not in n for n in names),
                    f"entries must be root-level: {names}",
                )
            os.remove(zip_path)

        self.app.processEvents()


if __name__ == "__main__":
    unittest.main(verbosity=2)
