"""
movers_table_widget.py
--------------------------
Tabella compatta per mostrare i "movers" di mercato (top gainers o top
losers): simbolo, prezzo corrente, variazione %, volume 24h in quote
currency.

Lo stesso widget viene usato due volte nella pagina Mercati (una per i
gainers, una per i losers), passando solo dati diversi.
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
    QAbstractItemView,
)

from styles.theme import COLORS


class MoversTableWidget(QWidget):

    def __init__(self, title: str, positive_color: bool, row_count: int = 8, parent=None):
        """
        title: intestazione mostrata sopra la tabella (es. "Top Gainers (24h)")
        positive_color: se True la colonna variazione % usa il colore
            "success" per evidenziare i valori, altrimenti "danger".
            (la tabella mostra comunque il segno reale del numero,
            questo controlla solo l'accento cromatico del blocco)
        row_count: numero di righe che la tabella mostrerà tipicamente.
            Usato per calcolare un'altezza minima esplicita: senza di
            essa, dentro un layout verticale con altri elementi sopra
            e sotto, una QTableWidget può ridursi fino a mostrare solo
            l'intestazione (bug osservato: "si vede solo la riga delle
            colonne"). Impostare un'altezza minima coerente con le
            righe attese risolve il problema indipendentemente da come
            si comporta il resto del layout della pagina.
        """
        super().__init__(parent)
        self._accent_color = COLORS["success"] if positive_color else COLORS["danger"]
        self._row_count = row_count

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        title_label = QLabel(title)
        title_label.setStyleSheet(f"""
            color: {COLORS['text_primary']};
            font-size: 13px;
            font-weight: 600;
        """)
        layout.addWidget(title_label)

        self._table = QTableWidget(0, 4)
        self._table.setHorizontalHeaderLabels(["Simbolo", "Prezzo", "Var. 24h", "Volume 24h"])
        self._table.verticalHeader().setVisible(False)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self._table.setShowGrid(False)
        for col in range(4):
            self._table.horizontalHeader().setSectionResizeMode(col, QHeaderView.ResizeMode.Stretch)

        # Altezza minima esplicita: header (~32px) + una riga fissa di
        # 28px per ogni riga attesa + un margine per il bordo. Senza
        # questo, la tabella può essere compressa dal layout esterno
        # fino a mostrare solo l'intestazione delle colonne.
        header_height = 32
        row_height = 28
        self._table.verticalHeader().setDefaultSectionSize(row_height)
        min_height = header_height + (row_height * self._row_count) + 4
        self._table.setMinimumHeight(min_height)

        self._table.setStyleSheet(f"""
            QTableWidget {{
                background-color: {COLORS['bg_elevated']};
                border: 1px solid {COLORS['border']};
                border-radius: 8px;
                gridline-color: {COLORS['border']};
            }}
            QHeaderView::section {{
                background-color: {COLORS['bg_secondary']};
                color: {COLORS['text_secondary']};
                border: none;
                padding: 6px;
                font-size: 11px;
            }}
            QTableWidget::item {{
                padding: 5px;
                color: {COLORS['text_primary']};
                font-size: 12px;
            }}
        """)

        layout.addWidget(self._table)

    def set_rows(self, tickers: list):
        """
        tickers: lista di oggetti TickerInfo (core.market_data_client),
        già ordinati nell'ordine in cui vanno mostrati (il widget non
        ordina autonomamente).
        """
        self._table.setRowCount(len(tickers))

        for row, ticker in enumerate(tickers):
            display_symbol = self._format_symbol(ticker.symbol)

            self._set_item(row, 0, display_symbol)
            self._set_item(row, 1, f"{ticker.last_price:,.4f}".rstrip("0").rstrip("."))

            change_item = QTableWidgetItem(f"{ticker.price_change_percent:+.2f}%")
            change_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            change_color = COLORS["success"] if ticker.price_change_percent >= 0 else COLORS["danger"]
            change_item.setForeground(self._to_qcolor(change_color))
            self._table.setItem(row, 2, change_item)

            self._set_item(row, 3, self._format_volume(ticker.quote_volume))

    def clear(self):
        self._table.setRowCount(0)

    # ------------------------------------------------------------------
    def _set_item(self, row: int, col: int, text: str):
        item = QTableWidgetItem(text)
        item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        self._table.setItem(row, col, item)

    @staticmethod
    def _format_symbol(symbol: str) -> str:
        """Trasforma 'BTCUSDT' in 'BTC/USDT' per leggibilità. Assume
        quote asset USDT (coerente col filtro applicato a monte nella
        pagina, che mostra solo coppie *USDT)."""
        if symbol.endswith("USDT"):
            base = symbol[: -len("USDT")]
            return f"{base}/USDT"
        return symbol

    @staticmethod
    def _format_volume(volume: float) -> str:
        if volume >= 1_000_000_000:
            return f"{volume / 1_000_000_000:.2f}B"
        if volume >= 1_000_000:
            return f"{volume / 1_000_000:.2f}M"
        if volume >= 1_000:
            return f"{volume / 1_000:.2f}K"
        return f"{volume:.2f}"

    @staticmethod
    def _to_qcolor(color_hex: str):
        from PySide6.QtGui import QColor
        return QColor(color_hex)
