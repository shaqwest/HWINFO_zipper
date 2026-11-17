from __future__ import annotations

import os
import tempfile
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from graph_renderer import render_csv_graphs
from parser_engine import parse_hwinfo_csv


class BatchConvertWorker(QThread):
    """QThread worker that converts HWiNFO64 CSVs into a single temp ZIP."""

    file_started = Signal(int, str)
    file_progress = Signal(int, int)
    file_finished = Signal(int, bool, str)
    batch_completed = Signal(str, list, list)

    def __init__(self, filepaths: list[str], all_sensors: bool = False, parent=None):
        super().__init__(parent)
        self.filepaths = filepaths
        self.all_sensors = all_sensors

    def run(self) -> None:
        if not self.filepaths:
            self.batch_completed("", [], [])
            return

        with tempfile.NamedTemporaryFile(
            delete=False, suffix=".zip", prefix="hwinfo_zipper_"
        ) as tmp_handle:
            temp_zip_path = tmp_handle.name

        succeeded: list[str] = []
        failed: list[tuple[str, str]] = []
        used_stems: set[str] = set()  # dedupe unique stems across parallel queues

        try:
            for idx, filepath in enumerate(self.filepaths):
                filename = os.path.basename(filepath)
                self.file_started.emit(idx, filename)
                self.file_progress.emit(idx, 0)

                try:
                    parsed = parse_hwinfo_csv(filepath, all_sensors=self.all_sensors)
                except Exception as exc:
                    self._finish_file(
                        idx, False, filename, type(exc).__name__ + ": " + str(exc)
                    )
                    failed.append((filename, str(exc)))
                    continue

                self.file_progress.emit(idx, 20)

                try:
                    graphs = render_csv_graphs(
                        parsed,
                        csv_stem=filename,
                        progress_cb=self._make_render_progress_cb(idx),
                    )
                except Exception as exc:
                    self._finish_file(
                        idx, False, filename, type(exc).__name__ + ": " + str(exc)
                    )
                    failed.append((filename, str(exc)))
                    continue

                unique_stem = self._next_unique_stem(filename, used_stems)
                self._write_zip_entries(
                    temp_zip_path,
                    [(unique_stem + ".txt", parsed["summary_txt"].encode("utf-8"))],
                    [(g[0], g[1]) for g in graphs],
                )

                self.file_progress.emit(idx, 100)
                self.file_finished.emit(idx, True, "")
                succeeded.append(filename)
        finally:
            import zipfile

            try:
                with zipfile.ZipFile(temp_zip_path, "r") as zf:
                    bad = zf.testzip()
            except Exception:
                bad = "unreadable"

            if not succeeded and bad is None:
                try:
                    os.remove(temp_zip_path)
                except OSError:
                    pass
                temp_zip_path = ""

            self.batch_completed.emit(temp_zip_path, succeeded, failed)

    def _make_render_progress_cb(self, idx: int):
        def progress_cb(done: int, total: int) -> None:
            pct = 20 + int(75 * done / max(1, total))
            self.file_progress.emit(idx, pct)

        return progress_cb

    def _next_unique_stem(self, filename: str, used_stems: set[str]) -> str:
        raw_stem = Path(filename).stem
        candidate = sanitize_name(raw_stem)
        if candidate not in used_stems:
            used_stems.add(candidate)
            return candidate

        n = 2
        while f"{candidate}_{n}" in used_stems:
            n += 1
        unique = f"{candidate}_{n}"
        used_stems.add(unique)
        return unique

    def _finish_file(self, idx: int, success: bool, filename: str, reason: str) -> None:
        self.file_finished.emit(idx, success, reason)

    def _write_zip_entries(
        self, zip_path: str, text_entries: list[tuple[str, bytes]], jpeg_entries: list[tuple[str, bytes]]
    ) -> None:
        import zipfile

        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for name, data in text_entries:
                zf.writestr(name, data)
            for name, data in jpeg_entries:
                zf.writestr(name, data)


def sanitize_name(name: str) -> str:
    import re

    cleaned = re.sub(r"[^A-Za-z0-9]+", "_", str(name)).strip("_")
    return cleaned or "Sensor"
