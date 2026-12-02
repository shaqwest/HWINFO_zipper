from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

# Must be set before importing PySide6 widgets.
os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtWidgets import QApplication  # noqa: E402

from app_ui import MainWindow  # noqa: E402


class TestStep4Smoke(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.window = MainWindow()
        self.window.show()

    def tearDown(self) -> None:
        self.window.close()

    def test_idle_and_single_file_visibility(self) -> None:
        conv = self.window.conveyor
        self.assertTrue(conv.center_card.isVisible())
        self.assertTrue(conv.center_card.isIdle())
        self.assertFalse(conv.left_card.isVisible())
        self.assertFalse(conv.right_card.isVisible())

        self.window.file_paths = ["solo.csv"]
        conv.set_queue(["solo.csv"])
        self.window._on_file_started(0, "solo.csv")

        self.assertTrue(conv.center_card.isVisible())
        self.assertTrue(conv.center_card.isActive())
        self.assertEqual(conv.center_card.filename(), "solo.csv")
        self.assertFalse(conv.left_card.isVisible())
        self.assertFalse(conv.right_card.isVisible())

    def test_progress_resets_and_three_slot_conveyor_shifts(self) -> None:
        files = ["run1.csv", "run2.csv", "run3.csv"]
        self.window.file_paths = files
        conv = self.window.conveyor
        conv.set_queue(files)

        # File 0 starts.
        self.window._on_file_started(0, "run1.csv")
        self.assertEqual(self.window.progress.value(), 0)
        self.assertFalse(conv.left_card.isVisible())
        self.assertEqual(conv.center_card.filename(), "run1.csv")
        self.assertTrue(conv.right_card.isVisible())
        self.assertEqual(conv.right_card.filename(), "run2.csv")

        # Live progress update.
        self.window._on_file_progress(0, 55)
        self.assertEqual(self.window.progress.value(), 55)

        # File 0 fails -> file 1 starts -> progress resets, left card shows failed status.
        self.window._on_file_finished(0, False, "bad csv")
        self.window._on_file_started(1, "run2.csv")
        self.assertEqual(self.window.progress.value(), 0)

        self.assertTrue(conv.left_card.isVisible())
        self.assertEqual(conv.left_card.filename(), "run1.csv")
        self.assertEqual(conv.left_card.status(), False)
        self.assertAlmostEqual(conv.left_card.opacity(), 0.38, places=2)

        self.assertEqual(conv.center_card.filename(), "run2.csv")
        self.assertTrue(conv.center_card.isActive())
        self.assertAlmostEqual(conv.center_card.opacity(), 1.0, places=2)

        self.assertTrue(conv.right_card.isVisible())
        self.assertEqual(conv.right_card.filename(), "run3.csv")
        self.assertAlmostEqual(conv.right_card.opacity(), 0.38, places=2)

    def test_batch_completed_warns_saves_and_cleans_temp_zip(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            temp_zip = Path(tmpdir) / "temp_out.zip"
            dest_zip = Path(tmpdir) / "saved_out.zip"
            temp_zip.write_bytes(b"PK\x05\x06" + b"\x00" * 18)

            self.window._worker_running = True
            with (
                patch("app_ui.QMessageBox.warning") as mock_warn,
                patch(
                    "app_ui.QFileDialog.getSaveFileName",
                    return_value=(str(dest_zip), "ZIP Archive (*.zip)"),
                ) as mock_save,
            ):
                self.window._on_batch_completed(
                    str(temp_zip),
                    ["valid.csv"],
                    [("broken.csv", "corrupt data")],
                )

            mock_warn.assert_called_once()
            mock_save.assert_called_once()
            self.assertFalse(self.window._worker_running)
            self.assertTrue(self.window.upload_btn.isEnabled())
            self.assertTrue(dest_zip.is_file())
            self.assertFalse(temp_zip.exists())

    def test_cancel_save_still_deletes_temp_zip(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            temp_zip = Path(tmpdir) / "temp_cancel.zip"
            temp_zip.write_bytes(b"PK\x05\x06" + b"\x00" * 18)

            with patch(
                "app_ui.QFileDialog.getSaveFileName",
                return_value=("", ""),
            ):
                self.window._on_batch_completed(str(temp_zip), ["valid.csv"], [])

            self.assertFalse(temp_zip.exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
