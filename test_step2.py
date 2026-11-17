from __future__ import annotations

import os
import tempfile
import unittest

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from graph_renderer import render_csv_graphs
from parser_engine import parse_hwinfo_csv

CSV_HDR = [
    "Date",
    "Time",
    "Framerate [FPS]",
    "CPU (Tctl/Tdie) [°C]",
    "GPU Temperature [°C]",
    "CPU Package Power [W]",
    "Thermal Throttling [Yes/No]",
    "TotalHost WHEA Errors",
]
CSV_LINES = [
    "17.11.2026,15:00:00.000,144.0,68.5,61.0,28.4,No,0",
    "17.11.2026,15:00:01.000,142.5,72.0,63.2,31.0,Yes,0",
    "17.11.2026,15:00:02.000,138.0,74.1,64.0,32.5,No,1",
    "17.11.2026,15:00:03.000,139.5,70.2,62.5,29.8,No,0",
    "17.11.2026,15:00:04.000,141.0,73.8,65.1,33.0,No,1",
    "17.11.2026,15:00:05.000,140.2,69.0,60.4,27.9,Yes,0",
    "17.11.2026,15:00:06.000,139.0,71.5,63.8,30.2,No,0",
    "17.11.2026,15:00:07.000,143.1,70.0,62.0,28.6,No,1",
    "17.11.2026,15:00:08.000,142.0,72.4,64.5,31.8,No,0",
    "17.11.2026,15:00:09.000,140.8,68.9,61.2,28.1,No,0",
    "17.11.2026,15:00:10.000,141.6,73.1,63.9,32.4,No,0",
]


class TestRenderCsvGraphs(unittest.TestCase):
    def setUp(self):
        csv_text = ",".join(CSV_HDR) + "\r\n" + "\r\n".join(CSV_LINES)
        fd, self.csv_path = tempfile.mkstemp(suffix=".csv")
        os.close(fd)
        with open(self.csv_path, "w", encoding="cp1252", newline="") as f:
            f.write(csv_text)

    def tearDown(self):
        if os.path.exists(self.csv_path):
            os.remove(self.csv_path)

    def _load_parsed(self):
        return parse_hwinfo_csv(self.csv_path, all_sensors=False)

    def test_render_returns_jpegs_with_expected_filenames_and_progress(self):
        calls: list[tuple[int, int]] = []

        def progress(idx, total):
            calls.append((idx, total))

        parsed = self._load_parsed()
        results = render_csv_graphs(parsed, "test_run", progress_cb=progress)

        self.assertEqual(len(results), len(parsed["plot_groups"]))
        self.assertEqual(
            calls,
            [(idx, len(results)) for idx in range(1, len(results) + 1)],
        )

        for filename, jpeg in results:
            self.assertTrue(filename.endswith(".jpeg"))
            self.assertRegex(
                filename,
                r"^test_run_graph\d{2}_[A-Za-z0-9_]+\.jpeg$",
                msg=f"Unexpected filename: {filename!r}",
            )
            self.assertTrue(jpeg.startswith(b"\xff\xd8\xff"), msg=f"{filename} is not a JPEG")
            self.assertGreater(len(jpeg), 100)

    def test_no_figures_leaked(self):
        parsed = self._load_parsed()
        render_csv_graphs(parsed, "test_run")
        self.assertEqual(len(plt.get_fignums()), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
