"""
portfolio_history_widget.py
-------------------------------
Piccolo grafico a linea che mostra l'andamento del valore totale del
portfolio nel tempo, basato sui punti registrati localmente da
core.portfolio_history (Binance non offre uno storico pronto: lo
costruiamo noi un punto alla volta, ad ogni aggiornamento del
Portfolio).

Mostra una sola serie alla volta (USDT o EUR, selezionabile da fuori
tramite set_points), con l'asse X in date leggibili invece che in
timestamp grezzi.
"""

from datetime import datetime
from typing import List

import pyqtgraph as pg
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget, QVBoxLayout, QLabel

from styles.theme import COLORS
from core.portfolio_history import PortfolioHistoryPoint


class _DateAxisItem(pg.AxisItem):
    """Asse X personalizzato che converte i timestamp Unix in etichette
    data/ora leggibili, invece di mostrare numeri grezzi."""

    def tickStrings(self, values, scale, spacing):
        labels = []
        for value in values:
            try:
                dt = datetime.fromtimestamp(value)
                labels.append(dt.strftime("%d/%m %H:%M"))
            except (ValueError, OverflowError, OSError):
                labels.append("")
        return labels


class PortfolioHistoryWidget(QWidget):

    def __init__(self, parent=None):
        super().__init__(parent)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self._title_label = QLabel("Andamento portfolio")
        self._title_label.setStyleSheet(f"""
            color: {COLORS['text_primary']};
            font-size: 13px;
            font-weight: 600;
        """)
        layout.addWidget(self._title_label)

        self._empty_label = QLabel(
            "Nessuno storico ancora disponibile: verrà registrato un punto "
            "ogni volta che aggiorni il portfolio, a partire da ora."
        )
        self._empty_label.setWordWrap(True)
        self._empty_label.setStyleSheet(f"""
            color: {COLORS['text_disabled']};
            font-size: 11.5px;
            font-style: italic;
        """)
        layout.addWidget(self._empty_label)

        self._plot_widget = pg.PlotWidget(axisItems={"bottom": _DateAxisItem(orientation="bottom")})
        self._plot_widget.showGrid(x=True, y=True, alpha=0.15)
        self._plot_widget.getAxis("left").setWidth(55)
        self._plot_widget.setMinimumHeight(160)
        self._plot_widget.setVisible(False)
        layout.addWidget(self._plot_widget)

        self._curve = None

    def set_points(self, points: List[PortfolioHistoryPoint], use_eur: bool = False):
        """
        Aggiorna il grafico con i punti storici indicati.

        use_eur: se True mostra la serie in EUR, altrimenti in USDT.
        Con meno di 2 punti il grafico resta nascosto (una singola
        misurazione non costituisce un "andamento" da disegnare).
        """
        if self._curve is not None:
            self._plot_widget.removeItem(self._curve)
            self._curve = None

        if len(points) < 2:
            self._plot_widget.setVisible(False)
            self._empty_label.setVisible(True)
            return

        self._empty_label.setVisible(False)
        self._plot_widget.setVisible(True)

        x_values = [p.timestamp.timestamp() for p in points]
        y_values = [p.total_value_eur if use_eur else p.total_value_usdt for p in points]

        unit = "EUR" if use_eur else "USDT"
        self._plot_widget.getAxis("left").setLabel(unit)

        self._curve = self._plot_widget.plot(
            x_values, y_values,
            pen=pg.mkPen(COLORS["accent"], width=2),
            symbol="o",
            symbolSize=5,
            symbolBrush=pg.mkBrush(COLORS["accent"]),
            symbolPen=None,
        )

        self._plot_widget.enableAutoRange(axis="xy")
        self._plot_widget.autoRange()
