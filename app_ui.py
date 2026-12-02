from __future__ import annotations

import os
import shutil
from pathlib import Path

from PySide6.QtCore import (
    QEasingCurve,
    QPoint,
    QPropertyAnimation,
    QRect,
    Qt,
)
from PySide6.QtGui import (
    QColor,
    QFont,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from batch_worker import BatchConvertWorker

# Matte dark design tokens.
MATTE_DARK = QColor("#181A1F")
CARD_SURFACE = QColor("#20232A")
BORDER_SUBTLE = QColor("#2E333D")
ACCENT = QColor("#3B82F6")
MUTED = QColor("#8B949E")
PRIMARY = QColor("#F3F4F6")
GREEN = QColor("#34D399")
RED = QColor("#F87171")


class CsvCardWidget(QWidget):
    """Crisp-vector CSV document card with folded corner, CSV badge,
    elided filename, optional subtitle badge, and status indicator."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._filename = ""
        self._active = False
        self._idle = True
        self._status: bool | None = None  # True=ok, False=failed, None=pending
        self._subtitle = ""

        self._opacity_effect = QGraphicsOpacityEffect(self)
        self._opacity_effect.setOpacity(1.0)
        self.setGraphicsEffect(self._opacity_effect)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

    def setOpacity(self, value: float) -> None:
        self._opacity_effect.setOpacity(max(0.0, min(1.0, float(value))))

    def opacity(self) -> float:
        return float(self._opacity_effect.opacity())

    def setFilename(self, filename: str) -> None:
        self._filename = os.path.basename(filename) if filename else ""
        self.update()

    def filename(self) -> str:
        return self._filename

    def setActive(self, active: bool) -> None:
        self._active = bool(active)
        if active:
            self._idle = False
        self.update()

    def isActive(self) -> bool:
        return self._active

    def setIdle(self, idle: bool) -> None:
        self._idle = bool(idle)
        if idle:
            self._active = False
            self._status = None
            self._subtitle = ""
        self.update()

    def isIdle(self) -> bool:
        return self._idle

    def setStatus(self, ok: bool | None) -> None:
        self._status = ok
        self.update()

    def status(self) -> bool | None:
        return self._status

    def setSubtitle(self, subtitle: str) -> None:
        self._subtitle = subtitle
        self.update()

    def subtitle(self) -> str:
        return self._subtitle

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        rect = self.rect().adjusted(1, 1, -1, -1)

        # Card surface + border.
        painter.setBrush(CARD_SURFACE)
        border_color = ACCENT if self._active else BORDER_SUBTLE
        border_width = 2 if self._active else 1
        painter.setPen(QPen(border_color, border_width))
        painter.drawRoundedRect(rect, 10, 10)

        # Top accent strip when active.
        if self._active:
            strip = QRect(rect.left() + 10, rect.top() + 1, rect.width() - 20, 3)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(ACCENT)
            painter.drawRoundedRect(strip, 2, 2)

        # Idle empty state.
        if self._idle:
            painter.setPen(MUTED)
            painter.setFont(QFont("Segoe UI", 10))
            painter.drawText(
                rect.adjusted(14, 14, -14, -14),
                Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                self._filename or "Select 1 or more CSV logs to begin",
            )
            painter.end()
            return

        # Folded-corner document icon.
        doc_w, doc_h, fold = 42, 50, 11
        doc_x = rect.left() + 18
        doc_y = rect.top() + 18
        doc_path = QPainterPath()
        doc_path.moveTo(doc_x, doc_y)
        doc_path.lineTo(doc_x + doc_w - fold, doc_y)
        doc_path.lineTo(doc_x + doc_w, doc_y + fold)
        doc_path.lineTo(doc_x + doc_w, doc_y + doc_h)
        doc_path.lineTo(doc_x, doc_y + doc_h)
        doc_path.closeSubpath()

        painter.setBrush(QColor("#1A1D24"))
        painter.setPen(QPen(ACCENT if self._active else BORDER_SUBTLE, 1.4))
        painter.drawPath(doc_path)

        # Folded corner triangle.
        fold_path = QPainterPath()
        fold_path.moveTo(doc_x + doc_w - fold, doc_y)
        fold_path.lineTo(doc_x + doc_w - fold, doc_y + fold)
        fold_path.lineTo(doc_x + doc_w, doc_y + fold)
        fold_path.closeSubpath()
        painter.setBrush(QColor("#2A303C"))
        painter.drawPath(fold_path)

        # "CSV" badge inside icon.
        badge_rect = QRect(doc_x + 4, doc_y + 24, doc_w - 8, 17)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(ACCENT if self._active else BORDER_SUBTLE)
        painter.drawRoundedRect(badge_rect, 4, 4)
        painter.setPen(PRIMARY)
        painter.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
        painter.drawText(badge_rect, Qt.AlignmentFlag.AlignCenter, "CSV")

        # Subtitle badge (top-right, e.g. "+2 done" / "+3 queued").
        if self._subtitle:
            sub_rect = QRect(doc_x + doc_w + 10, doc_y, rect.right() - (doc_x + doc_w + 22), 20)
            painter.setFont(QFont("Segoe UI", 8, QFont.Weight.DemiBold))
            painter.setPen(ACCENT if self._active else MUTED)
            painter.drawText(
                sub_rect,
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                self._subtitle,
            )

        # Status dot (green=ok, red=failed).
        if self._status is not None:
            dot_color = GREEN if self._status else RED
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(dot_color)
            painter.drawEllipse(rect.right() - 20, rect.bottom() - 20, 8, 8)

        # Elided filename.
        name_rect = QRect(rect.left() + 14, doc_y + doc_h + 10, rect.width() - 36, 24)
        name_font = QFont("Segoe UI", 10, QFont.Weight.DemiBold)
        painter.setFont(name_font)
        painter.setPen(PRIMARY)
        elided = painter.fontMetrics().elidedText(
            self._filename,
            Qt.TextElideMode.ElideMiddle,
            name_rect.width(),
        )
        painter.drawText(
            name_rect,
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            elided,
        )

        painter.end()


class ConveyorWidget(QWidget):
    """Horizontal 3-slot conveyor: Left completed | Center active | Right queued."""

    CARD_W = 210
    CARD_H = 114
    GAP = 22

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._files: list[str] = []
        self._statuses: dict[int, bool] = {}
        self._animations: list[QPropertyAnimation] = []

        total_w = self.CARD_W * 3 + self.GAP * 2
        self.setFixedSize(total_w, self.CARD_H + 8)

        self.left_card = CsvCardWidget(self)
        self.center_card = CsvCardWidget(self)
        self.right_card = CsvCardWidget(self)

        self._slot_pos = [
            QPoint(0, 4),
            QPoint(self.CARD_W + self.GAP, 4),
            QPoint((self.CARD_W + self.GAP) * 2, 4),
        ]
        for card, pos in zip(
            (self.left_card, self.center_card, self.right_card), self._slot_pos
        ):
            card.setFixedSize(self.CARD_W, self.CARD_H)
            card.move(pos)

        self.set_idle()

    def set_idle(self) -> None:
        self._stop_animations()
        self._files = []
        self._statuses.clear()

        self.left_card.hide()
        self.right_card.hide()

        self.center_card.setFilename("Select 1 or more CSV logs to begin")
        self.center_card.setIdle(True)
        self.center_card.setOpacity(1.0)
        self.center_card.move(self._slot_pos[1])
        self.center_card.show()

    def set_queue(self, filepaths: list[str]) -> None:
        self._files = [os.path.basename(p) for p in filepaths]
        self._statuses.clear()
        if not self._files:
            self.set_idle()
            return
        self.show_index(0, animate=False)

    def mark_finished(self, idx: int, ok: bool) -> None:
        self._statuses[idx] = ok
        if idx < len(self._files) and self.center_card.filename() == self._files[idx]:
            self.center_card.setStatus(ok)

    def show_index(self, idx: int, animate: bool = True) -> None:
        n = len(self._files)
        if n == 0 or idx < 0 or idx >= n:
            self.set_idle()
            return

        self._stop_animations()

        # Left slot: most recently completed file (hidden for single-file or idx == 0).
        if n > 1 and idx >= 1:
            self.left_card.setIdle(False)
            self.left_card.setActive(False)
            self.left_card.setFilename(self._files[idx - 1])
            self.left_card.setStatus(self._statuses.get(idx - 1, True))
            self.left_card.setSubtitle(f"+{idx - 1} more" if idx > 1 else "Done")
            self.left_card.setOpacity(0.38)
            self.left_card.show()
        else:
            self.left_card.hide()

        # Center slot: active file.
        self.center_card.setIdle(False)
        self.center_card.setActive(True)
        self.center_card.setFilename(self._files[idx])
        self.center_card.setStatus(self._statuses.get(idx))
        self.center_card.setSubtitle(f"{idx + 1} / {n}")
        self.center_card.setOpacity(1.0)
        self.center_card.show()

        # Right slot: next queued file.
        if n > 1 and idx + 1 < n:
            remaining = n - idx - 2
            self.right_card.setIdle(False)
            self.right_card.setActive(False)
            self.right_card.setFilename(self._files[idx + 1])
            self.right_card.setStatus(None)
            self.right_card.setSubtitle(
                f"+{remaining} queued" if remaining > 0 else "Up next"
            )
            self.right_card.setOpacity(0.38)
            self.right_card.show()
        else:
            self.right_card.hide()

        if animate and n > 1 and idx > 0:
            self._animate_shift_left()
        else:
            for card, pos in zip(
                (self.left_card, self.center_card, self.right_card), self._slot_pos
            ):
                card.move(pos)

    def _animate_shift_left(self) -> None:
        shift_px = 34
        for card, end_pos in zip(
            (self.left_card, self.center_card, self.right_card), self._slot_pos
        ):
            if not card.isVisible():
                card.move(end_pos)
                continue
            start_pos = QPoint(end_pos.x() + shift_px, end_pos.y())
            card.move(start_pos)
            anim = QPropertyAnimation(card, b"pos", self)
            anim.setDuration(190)
            anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            anim.setStartValue(start_pos)
            anim.setEndValue(end_pos)
            anim.start()
            self._animations.append(anim)

    def _stop_animations(self) -> None:
        for anim in self._animations:
            anim.stop()
        self._animations.clear()


class MainWindow(QMainWindow):
    """Minimalist 3-slot conveyor converter UI."""

    def __init__(self) -> None:
        super().__init__()
        self.file_paths: list[str] = []
        self.active_index = 0
        self._worker: BatchConvertWorker | None = None
        self._worker_running = False

        self.setWindowTitle("HWiNFO64 CSV to ZIP Converter")
        self.setFixedSize(740, 420)
        self.setStyleSheet(f"QMainWindow {{ background-color: {MATTE_DARK.name()}; }}")

        self._build_ui()

    def _build_ui(self) -> None:
        central = QWidget()
        central.setStyleSheet(f"background-color: {MATTE_DARK.name()};")
        self.setCentralWidget(central)

        layout = QVBoxLayout(central)
        layout.setContentsMargins(28, 22, 28, 22)
        layout.setSpacing(14)

        # Header.
        header = QLabel("HWiNFO64 CSV to ZIP Converter")
        header.setFont(QFont("Segoe UI", 17, QFont.Weight.Bold))
        header.setStyleSheet(f"color: {PRIMARY.name()};")
        layout.addWidget(header)

        # Controls card.
        controls = QWidget()
        controls.setStyleSheet(
            f"background-color: {CARD_SURFACE.name()}; "
            f"border: 1px solid {BORDER_SUBTLE.name()}; border-radius: 10px;"
        )
        c_layout = QVBoxLayout(controls)
        c_layout.setContentsMargins(16, 14, 16, 14)
        c_layout.setSpacing(12)

        row_layout = QHBoxLayout()
        row_layout.setSpacing(14)

        self.upload_btn = QPushButton("Upload CSV Logs")
        self.upload_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.upload_btn.setStyleSheet(
            f"QPushButton {{ background-color: {ACCENT.name()}; color: {PRIMARY.name()}; "
            f"border: none; border-radius: 6px; padding: 8px 16px; "
            f"font: 600 11pt 'Segoe UI'; }} "
            f"QPushButton:hover {{ background-color: #2563EB; }} "
            f"QPushButton:disabled {{ background-color: {BORDER_SUBTLE.name()}; "
            f"color: {MUTED.name()}; }}"
        )
        self.upload_btn.clicked.connect(self._on_upload_clicked)

        self.all_sensors_cb = QCheckBox(
            "Extract All Active Sensors (uncheck for Smart Grouped Mode)"
        )
        self.all_sensors_cb.setStyleSheet(
            f"QCheckBox {{ color: {MUTED.name()}; font: 10pt 'Segoe UI'; border: none; }} "
            f"QCheckBox::indicator {{ width: 16px; height: 16px; border: 1px solid "
            f"{BORDER_SUBTLE.name()}; border-radius: 4px; background: {MATTE_DARK.name()}; }} "
            f"QCheckBox::indicator:checked {{ background: {ACCENT.name()}; "
            f"border-color: {ACCENT.name()}; }}"
        )

        row_layout.addWidget(self.upload_btn)
        row_layout.addWidget(self.all_sensors_cb)
        row_layout.addStretch(1)
        c_layout.addLayout(row_layout)

        # Progress bar.
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setFormat("%p%")
        self.progress.setFixedHeight(20)
        self.progress.setStyleSheet(
            f"QProgressBar {{ background-color: {MATTE_DARK.name()}; "
            f"border: 1px solid {BORDER_SUBTLE.name()}; border-radius: 6px; "
            f"color: {PRIMARY.name()}; text-align: center; font: 600 9pt 'Segoe UI'; }} "
            f"QProgressBar::chunk {{ background-color: {ACCENT.name()}; border-radius: 5px; }}"
        )
        c_layout.addWidget(self.progress)

        self.status_label = QLabel("Ready — 100% offline batch telemetry converter")
        self.status_label.setStyleSheet(
            f"color: {MUTED.name()}; font: 9pt 'Segoe UI'; border: none;"
        )
        c_layout.addWidget(self.status_label)

        layout.addWidget(controls)

        # Slot headers aligned above the 3 conveyor slots.
        slot_row = QHBoxLayout()
        slot_row.setSpacing(ConveyorWidget.GAP)
        for text, align in (
            ("COMPLETED", Qt.AlignmentFlag.AlignCenter),
            ("PROCESSING", Qt.AlignmentFlag.AlignCenter),
            ("UP NEXT", Qt.AlignmentFlag.AlignCenter),
        ):
            lbl = QLabel(text)
            lbl.setFixedWidth(ConveyorWidget.CARD_W)
            lbl.setAlignment(align)
            lbl.setStyleSheet(
                f"color: {MUTED.name()}; font: 600 8pt 'Segoe UI'; letter-spacing: 1px;"
            )
            slot_row.addWidget(lbl)
        layout.addLayout(slot_row)

        # Conveyor stage.
        self.conveyor = ConveyorWidget(self)
        layout.addWidget(self.conveyor, alignment=Qt.AlignmentFlag.AlignHCenter)
        layout.addStretch(1)

    def _set_controls_enabled(self, enabled: bool) -> None:
        self.upload_btn.setEnabled(enabled)
        self.all_sensors_cb.setEnabled(enabled)

    def _on_upload_clicked(self) -> None:
        if self._worker_running:
            return
        files, _ = QFileDialog.getOpenFileNames(
            self,
            "Select HWiNFO64 CSV Logs",
            "",
            "CSV Files (*.csv)",
        )
        if not files:
            return
        self.start_batch([str(p) for p in files])

    def start_batch(self, filepaths: list[str]) -> None:
        if not filepaths or self._worker_running:
            return
        self.file_paths = list(filepaths)
        self.active_index = 0
        self._worker_running = True
        self._set_controls_enabled(False)
        self.progress.setValue(0)
        self.conveyor.set_queue(self.file_paths)

        worker = BatchConvertWorker(
            self.file_paths,
            all_sensors=self.all_sensors_cb.isChecked(),
            parent=self,
        )
        worker.file_started.connect(self._on_file_started)
        worker.file_progress.connect(self._on_file_progress)
        worker.file_finished.connect(self._on_file_finished)
        worker.batch_completed.connect(self._on_batch_completed)
        worker.finished.connect(self._on_worker_thread_finished)
        self._worker = worker
        worker.start()

    def _on_file_started(self, idx: int, csv_filename: str) -> None:
        self.active_index = idx
        self.progress.setValue(0)
        self.status_label.setText(
            f"Converting ({idx + 1}/{len(self.file_paths)}): {csv_filename}"
        )
        self.conveyor.show_index(idx, animate=(idx > 0))

    def _on_file_progress(self, idx: int, pct: int) -> None:
        if idx == self.active_index:
            self.progress.setValue(max(0, min(100, int(pct))))

    def _on_file_finished(self, idx: int, ok: bool, reason: str) -> None:
        self.conveyor.mark_finished(idx, ok)
        if not ok:
            self.status_label.setText(f"Skipped failed file: {reason}")

    def _on_worker_thread_finished(self) -> None:
        self._worker = None

    def _on_batch_completed(
        self,
        temp_zip_path: str,
        succeeded: list[str],
        failed: list[tuple[str, str]],
    ) -> None:
        self._worker_running = False
        self._set_controls_enabled(True)

        # 1. Report any failed logs first.
        if failed:
            details = "\n".join(f"- {name}: {reason}" for name, reason in failed)
            QMessageBox.warning(
                self,
                "Some Logs Could Not Be Converted",
                f"{len(failed)} file(s) failed and were skipped:\n\n{details}",
            )

        # 2. Prompt Save As if at least one file succeeded; always remove temp ZIP.
        saved_path = ""
        if temp_zip_path:
            try:
                if succeeded:
                    default_name = (
                        f"{Path(succeeded[0]).stem}.zip"
                        if len(succeeded) == 1
                        else "hwinfo_logs_batch.zip"
                    )
                    dest_path, _ = QFileDialog.getSaveFileName(
                        self,
                        "Save Converted ZIP Archive",
                        default_name,
                        "ZIP Archive (*.zip)",
                    )
                    if dest_path:
                        shutil.copyfile(temp_zip_path, dest_path)
                        saved_path = dest_path
            except OSError as exc:
                QMessageBox.critical(
                    self,
                    "Save Failed",
                    f"Could not save ZIP archive:\n\n{exc}",
                )
            finally:
                try:
                    if os.path.exists(temp_zip_path):
                        os.remove(temp_zip_path)
                except OSError:
                    pass

        if saved_path:
            self.progress.setValue(100)
            self.status_label.setText(
                f"Saved {len(succeeded)} log(s) to {os.path.basename(saved_path)}"
            )
        elif succeeded:
            self.status_label.setText("Save canceled — temporary archive cleaned up")
        else:
            self.progress.setValue(0)
            self.status_label.setText("No valid CSV logs were converted")

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._worker is not None and self._worker.isRunning():
            self._worker.wait(3000)
        super().closeEvent(event)
