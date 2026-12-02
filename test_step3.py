from __future__ import annotations

import os
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication

from batch_worker import BatchConvertWorker


def _write_csv(path: Path, header: list[str], rows: list[list[str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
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
        self.app = QApplication.instance() or QApplication([])
        self.temp_dir = Path(tempfile.mkdtemp(prefix="hwinfo_worker_"))

        self.valid_a = self.temp_dir / "valid_a.csv"
        _write_csv(self.valid_a, self.CSV_HEADER, self.VALID_ROWS)

        self.broken_mid = self.temp_dir / "broken_mid.csv"
        _write_csv(
            self.broken_mid,
            self.CSV_HEADER,
            [["17.11.2026", "15:00:00.000", "garbage", "x", "y", "z", "w", "v"]],
        )

        self.valid_b = self.temp_dir / "valid_b.csv"
        _write_csv(
            self.valid_b,
            self.CSV_HEADER,
            [
                ["17.11.2026", "15:00:00.000", "141.0", "69.0", "62.0", "29.0", "No", "0"],
                ["17.11.2026", "15:00:01.000", "139.5", "71.5", "63.0", "30.0", "No", "0"],
            ],
        )

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _run_worker(self, filepaths: list[str], all_sensors: bool = False):
        worker = BatchConvertWorker(filepaths, all_sensors=all_sensors)
        result: dict = {"called": False, "zip_path": "", "succeeded": [], "failed": [], "progress": []}

        def on_progress(_idx: int, pct: int) -> None:
            result["progress"].append(pct)

        def on_completed(zp: str, succ: list[str], fl: list[tuple[str, str]]) -> None:
            result["called"] = True
            result["zip_path"] = zp
            result["succeeded"] = list(succ)
            result["failed"] = list(fl)

        worker.file_progress.connect(on_progress)
        worker.batch_completed.connect(on_completed)

        worker.start()
        self.assertTrue(worker.wait(15000), "Worker thread timed out")
        self.app.processEvents()
        return result

    def test_batch_worker_success_fail_counts_and_zip_content(self):
        res = self._run_worker([str(self.valid_a), str(self.broken_mid), str(self.valid_b)])

        self.assertTrue(res["called"])
        self.assertEqual(sorted(res["succeeded"]), ["valid_a.csv", "valid_b.csv"])
        self.assertEqual([f for f, _ in res["failed"]], ["broken_mid.csv"])
        self.assertTrue(res["failed"][0][1], "failed reason should be non-empty")
        self.assertIn(100, res["progress"])
        self.assertTrue(res["zip_path"] and os.path.isfile(res["zip_path"]))

        try:
            with zipfile.ZipFile(res["zip_path"]) as zf:
                names = zf.namelist()
                self.assertIn("valid_a.txt", names)
                self.assertIn("valid_b.txt", names)
                self.assertTrue(
                    any(n.startswith("valid_a_graph") and n.endswith(".jpeg") for n in names),
                    f"Missing valid_a JPEGs: {names}",
                )
                self.assertTrue(
                    any(n.startswith("valid_b_graph") and n.endswith(".jpeg") for n in names),
                    f"Missing valid_b JPEGs: {names}",
                )
                self.assertFalse(
                    any("_csv_graph" in n for n in names),
                    f"Unexpected _csv suffix in JPEG names: {names}",
                )
                self.assertTrue(
                    all(not n.startswith("./") and "/" not in n for n in names),
                    f"Entries must be root-level: {names}",
                )
        finally:
            if os.path.exists(res["zip_path"]):
                os.remove(res["zip_path"])

    def test_duplicate_stems_are_disambiguated(self):
        dup_a = self.temp_dir / "dir_a" / "session.csv"
        dup_b = self.temp_dir / "dir_b" / "session.csv"
        _write_csv(dup_a, self.CSV_HEADER, self.VALID_ROWS)
        _write_csv(dup_b, self.CSV_HEADER, self.VALID_ROWS)

        res = self._run_worker([str(dup_a), str(dup_b)])
        self.assertEqual(len(res["succeeded"]), 2)
        self.assertEqual(res["failed"], [])

        try:
            with zipfile.ZipFile(res["zip_path"]) as zf:
                names = zf.namelist()
                self.assertIn("session.txt", names)
                self.assertIn("session_2.txt", names)
                self.assertTrue(any(n.startswith("session_graph") for n in names))
                self.assertTrue(any(n.startswith("session_2_graph") for n in names))
        finally:
            if res["zip_path"] and os.path.exists(res["zip_path"]):
                os.remove(res["zip_path"])

    def test_all_failed_deletes_temp_zip_and_emits_empty_path(self):
        res = self._run_worker([str(self.broken_mid)])
        self.assertTrue(res["called"])
        self.assertEqual(res["succeeded"], [])
        self.assertEqual(len(res["failed"]), 1)
        self.assertEqual(res["zip_path"], "")

    def test_empty_queue_emits_cleanly(self):
        res = self._run_worker([])
        self.assertTrue(res["called"])
        self.assertEqual(res["zip_path"], "")
        self.assertEqual(res["succeeded"], [])
        self.assertEqual(res["failed"], [])


if __name__ == "__main__":
    unittest.main(verbosity=2)

