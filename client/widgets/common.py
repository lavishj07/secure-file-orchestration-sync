from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QProgressBar, QVBoxLayout, QWidget


class Card(QFrame):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("Card")


class StatCard(Card):
    def __init__(self, title: str, value: str = "—", hint: str = "") -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        t = QLabel(title)
        t.setObjectName("muted")
        self.value = QLabel(value)
        self.value.setObjectName("title")
        self.hint = QLabel(hint)
        self.hint.setObjectName("muted")
        layout.addWidget(t)
        layout.addWidget(self.value)
        layout.addWidget(self.hint)


class BarChart(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.data: dict[str, int] = {}
        self.setMinimumHeight(180)

    def set_data(self, data: dict[str, int]) -> None:
        self.data = data
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        from PySide6.QtGui import QColor, QPainter, QPen

        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        if not self.data:
            painter.setPen(QColor("#8b95a8"))
            painter.drawText(self.rect(), Qt.AlignCenter, "No storage data yet")
            return
        keys = list(self.data.keys())
        values = [max(0, v) for v in self.data.values()]
        peak = max(values) or 1
        w = self.width()
        h = self.height()
        gap = 12
        bar_w = max(16, (w - gap * (len(keys) + 1)) / len(keys))
        colors = ["#3b82f6", "#22c55e", "#a855f7", "#f59e0b", "#ef4444", "#14b8a6"]
        for i, key in enumerate(keys):
            x = gap + i * (bar_w + gap)
            bh = int((values[i] / peak) * (h - 40))
            painter.setBrush(QColor(colors[i % len(colors)]))
            painter.setPen(Qt.NoPen)
            painter.drawRoundedRect(int(x), h - 24 - bh, int(bar_w), bh, 8, 8)
            painter.setPen(QPen(QColor("#8b95a8")))
            painter.drawText(int(x), h - 6, int(bar_w), 16, Qt.AlignCenter, key[:8])


class Toast(QLabel):
    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setStyleSheet(
            "background:#111827; color:white; border-radius:12px; padding:10px 16px; font-weight:600;"
        )
        self.hide()
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)

    def show_message(self, text: str, ms: int = 2800) -> None:
        self.setText(text)
        self.adjustSize()
        self.move(self.parent().width() - self.width() - 24, 72)
        self.show()
        self.raise_()
        self._timer.start(ms)


class TransferRow(QFrame):
    def __init__(self, name: str) -> None:
        super().__init__()
        self.setObjectName("Card")
        layout = QVBoxLayout(self)
        top = QHBoxLayout()
        self.name = QLabel(name)
        self.status = QLabel("Queued")
        self.status.setObjectName("muted")
        top.addWidget(self.name)
        top.addStretch()
        top.addWidget(self.status)
        self.bar = QProgressBar()
        self.meta = QLabel("0 B / 0 B")
        self.meta.setObjectName("muted")
        layout.addLayout(top)
        layout.addWidget(self.bar)
        layout.addWidget(self.meta)
