import os
import tempfile
import unittest
from parser_engine import parse_hwinfo_csv


class TestParseHwInfoCsv(unittest.TestCase):
    def setUp(self):
        hdr = ",".join([
            "Date",
            "Time",
            "Framerate [FPS]",
            "CPU (Tctl/Tdie) [°C]",
            "GPU Temperature [°C]",
            "GPU Core Clock [MHz]",
            "CPU Package Power [W]",
            "Thermal Throttling [Yes/No]",
            "TotalHost WHEA Errors",
        ])
        csv_lines = [
            hdr,
            "17.11.2026,15:00:00.000,144.0,68.5,61.0,2150.0,28.4,No,0",
            "17.11.2026,15:00:01.000,142.5,72.0,63.2,2145.0,31.0,Yes,0",
            "17.11.2026,15:00:02.000,138.0,74.1,64.0,2140.0,32.5,No,1",
            hdr,
            ",,System: Test Laptop,,,,,,",
        ]
        fd_valid, self.valid_path = tempfile.mkstemp(suffix=".csv")
        os.close(fd_valid)
        with open(self.valid_path, "wb") as f:
            f.write("\r\n".join(csv_lines).encode("cp1252"))

        ragged_eof_hdr = hdr + ",GPU Clock (Effective) [MHz],"
        ragged_lines = [
            hdr + ",",
            "17.11.2026,15:00:00.000,144.0,68.5,61.0,2150.0,28.4,No,0,",
            "17.11.2026,15:00:01.000,142.5,72.0,63.2,2145.0,31.0,Yes,0,1320.5,",
            ragged_eof_hdr,
            ",,System: Test Laptop,,,,,,,,",
        ]
        fd_rag, self.ragged_path = tempfile.mkstemp(suffix=".csv")
        os.close(fd_rag)
        with open(self.ragged_path, "wb") as f:
            f.write("\r\n".join(ragged_lines).encode("cp1252"))

        fd_bad, self.corrupt_path = tempfile.mkstemp(suffix=".csv")
        os.close(fd_bad)
        with open(self.corrupt_path, "wb") as f:
            f.write(b"not,a,valid,hwinfo\r\nhello,world,foo,bar\r\n")

    def tearDown(self):
        for p in (self.valid_path, self.ragged_path, self.corrupt_path):
            if os.path.exists(p):
                os.remove(p)

    def test_valid_cp1252_csv_parses(self):
        res = parse_hwinfo_csv(self.valid_path, all_sensors=False)
        self.assertEqual(res["total_samples"], 3)
        self.assertEqual(res["duration_mmss"], "00:02")
        self.assertIn(
            "Thermal Throttling [Yes/No]", res["triggered_alerts"]
        )
        self.assertIn("TotalHost WHEA Errors", res["triggered_alerts"])
        self.assertIn("ANOMALY & LIMIT ALERTS", res["summary_txt"])
        groups = dict(res["plot_groups"])
        self.assertIn("FPS_and_Frametime", groups)
        self.assertIn("Alert_Flags", groups)
        self.assertIn("GPU Core Clock [MHz]", groups["GPU_Temps_and_Clocks"])
        self.assertNotIn("GPU Core Clock [MHz]", groups["CPU_Temps_and_Clocks"])

    def test_ragged_hwinfo_rows_adopt_eof_header_and_preserve_duration(self):
        res = parse_hwinfo_csv(self.ragged_path, all_sensors=False)
        self.assertEqual(res["total_samples"], 2)
        self.assertEqual(res["duration_mmss"], "00:01")
        self.assertIn("GPU Clock (Effective) [MHz]", res["df"].columns)
        self.assertFalse(any(not c.strip() for c in res["df"].columns))

    def test_all_sensors_chunks_by_four(self):
        res = parse_hwinfo_csv(self.valid_path, all_sensors=True)
        self.assertTrue(len(res["plot_groups"]) >= 2)
        self.assertLessEqual(len(res["plot_groups"][0][1]), 4)

    def test_corrupt_csv_raises_value_error(self):
        with self.assertRaises(ValueError):
            parse_hwinfo_csv(self.corrupt_path)


if __name__ == "__main__":
    unittest.main(verbosity=2)
