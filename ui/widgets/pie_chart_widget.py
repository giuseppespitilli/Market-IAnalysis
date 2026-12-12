"""
pie_chart_widget.py
----------------------
Widget grafico a torta disegnato manualmente con QPainter, senza
dipendere da QtCharts o da librerie di plotting esterne.

Riceve una lista di slice (etichetta, valore, colore) e li disegna
proporzionalmente. Pensato per essere riutilizzabile ovunque serva
una composizione percentuale (qui: portfolio; in futuro magari anche
allocazione per strategia, ecc.).
"""

from PySide6.QtCore import Qt, QRectF
from PySide6.QtGui import QPainter, QColor, QPen, QFont
from PySide6.QtWidgets import QWidget

from styles.theme import COLORS


class PieChartWidget(QWidget):

    def __init__(self, parent=None):
        super().__init__(parent)
        self._slices = []  # list of (label, value, color_hex)
        self.setMinimumSize(220, 220)

    def set_slices(self, slices: list):
        """
        slices: lista di tuple (label: str, value: float, color_hex: str)
        Valori <= 0 vengono ignorati. Se la lista è vuota dopo il filtro,
        il widget mostra un cerchio vuoto con un messaggio.
        """
        self._slices = [s for s in slices if s[1] > 0]
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        side = min(self.width(), self.height()) - 20
        if side <= 0:
            return

        rect = QRectF(
            (self.width() - side) / 2,
            (self.height() - side) / 2,
            side,
            side,
        )

        if not self._slices:
            self._draw_empty_state(painter, rect)
            painter.end()
            return

        total = sum(value for _, value, _ in self._slices)
        if total <= 0:
            self._draw_empty_state(painter, rect)
            painter.end()
            return

        start_angle = 90 * 16  # Qt usa 1/16 di grado; partiamo dalle 12 in punto
        for label, value, color_hex in self._slices:
            span_angle = int(-(value / total) * 360 * 16)
            painter.setBrush(QColor(color_hex))
            painter.setPen(QPen(QColor(COLORS["bg_primary"]), 2))
            painter.drawPie(rect, start_angle, span_angle)
            start_angle += span_angle

        # Foro centrale per ottenere un effetto "donut", più leggibile
        # di una torta piena su sfondo scuro.
        hole_ratio = 0.55
        hole_side = side * hole_ratio
        hole_rect = QRectF(
            rect.center().x() - hole_side / 2,
            rect.center().y() - hole_side / 2,
            hole_side,
            hole_side,
        )
        painter.setBrush(QColor(COLORS["bg_primary"]))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(hole_rect)

        painter.end()

    def _draw_empty_state(self, painter: QPainter, rect: QRectF):
        painter.setBrush(QColor(COLORS["bg_elevated"]))
        painter.setPen(QPen(QColor(COLORS["border"]), 1))
        painter.drawEllipse(rect)

        painter.setPen(QColor(COLORS["text_disabled"]))
        font = QFont()
        font.setPointSize(10)
        painter.setFont(font)
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "Nessun dato")
