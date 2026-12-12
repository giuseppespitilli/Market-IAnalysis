"""
watchlist_widget.py
-----------------------
Lista di coppie preferite, editabile: l'utente può aggiungere un nuovo
simbolo digitandolo in un campo di testo, o rimuovere un simbolo
esistente con un piccolo bottone "x" su ogni riga.

Ogni modifica viene salvata immediatamente su disco tramite
core.watchlist_manager, così non serve un pulsante "Salva" separato:
la watchlist è sempre persistita allo stato corrente.

Emette il segnale `symbol_selected(str)` quando l'utente clicca su un
simbolo della lista (per mostrarne il grafico), e `watchlist_changed()`
ogni volta che la lista viene modificata (utile alla pagina per
ricalcolare la variazione 1h sulla nuova lista, se l'opzione è attiva).
"""

from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QFrame,
)

from styles.theme import COLORS
from core.watchlist_manager import load_watchlist, save_watchlist


class WatchlistWidget(QWidget):

    symbol_selected = Signal(str)
    watchlist_changed = Signal(list)

    def __init__(self, parent=None):
        super().__init__(parent)

        self._symbols = load_watchlist()
        self._selected_symbol = None
        self._row_widgets = {}  # symbol -> QWidget riga, per poterle rimuovere singolarmente

        self._build_ui()
        self._refresh_rows()

        if self._symbols:
            self._select_symbol(self._symbols[0])

    # ------------------------------------------------------------------
    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        title_label = QLabel("Watchlist")
        title_label.setStyleSheet(f"""
            color: {COLORS['text_primary']};
            font-size: 13px;
            font-weight: 600;
        """)
        layout.addWidget(title_label)

        input_row = QHBoxLayout()
        input_row.setSpacing(6)

        self._input = QLineEdit()
        self._input.setPlaceholderText("Es. BTCUSDT")
        self._input.setStyleSheet(f"""
            QLineEdit {{
                background-color: {COLORS['bg_primary']};
                border: 1px solid {COLORS['border']};
                border-radius: 6px;
                padding: 6px 8px;
                color: {COLORS['text_primary']};
                font-size: 12px;
            }}
            QLineEdit:focus {{
                border: 1px solid {COLORS['accent']};
            }}
        """)
        self._input.returnPressed.connect(self._on_add_clicked)
        input_row.addWidget(self._input)

        add_btn = QPushButton("+")
        add_btn.setFixedSize(30, 30)
        add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        add_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {COLORS['accent']};
                color: white;
                border: none;
                border-radius: 6px;
                font-weight: 600;
            }}
            QPushButton:hover {{
                background-color: {COLORS['accent_hover']};
            }}
        """)
        add_btn.clicked.connect(self._on_add_clicked)
        input_row.addWidget(add_btn)

        layout.addLayout(input_row)

        self._error_label = QLabel()
        self._error_label.setWordWrap(True)
        self._error_label.setStyleSheet(f"color: {COLORS['danger']}; font-size: 11px;")
        self._error_label.setVisible(False)
        layout.addWidget(self._error_label)

        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        scroll_area.setStyleSheet("background: transparent;")

        self._rows_container = QWidget()
        self._rows_layout = QVBoxLayout(self._rows_container)
        self._rows_layout.setContentsMargins(0, 0, 0, 0)
        self._rows_layout.setSpacing(4)
        self._rows_layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        scroll_area.setWidget(self._rows_container)
        layout.addWidget(scroll_area, stretch=1)

    # ------------------------------------------------------------------
    def _refresh_rows(self):
        for symbol, row_widget in list(self._row_widgets.items()):
            self._rows_layout.removeWidget(row_widget)
            row_widget.deleteLater()
        self._row_widgets.clear()

        for symbol in self._symbols:
            row_widget = self._build_row(symbol)
            self._row_widgets[symbol] = row_widget
            self._rows_layout.addWidget(row_widget)

    def _build_row(self, symbol: str) -> QWidget:
        row = QFrame()
        is_selected = symbol == self._selected_symbol
        row.setStyleSheet(f"""
            QFrame {{
                background-color: {COLORS['bg_active'] if is_selected else 'transparent'};
                border-radius: 6px;
            }}
            QFrame:hover {{
                background-color: {COLORS['bg_hover']};
            }}
        """)
        row.setCursor(Qt.CursorShape.PointingHandCursor)

        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(8, 6, 6, 6)
        row_layout.setSpacing(6)

        label = QLabel(self._format_symbol(symbol))
        label.setStyleSheet(f"color: {COLORS['text_primary']}; font-size: 12.5px;")
        row_layout.addWidget(label)
        row_layout.addStretch(1)

        remove_btn = QPushButton("✕")
        remove_btn.setFixedSize(20, 20)
        remove_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        remove_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: transparent;
                border: none;
                color: {COLORS['text_disabled']};
                font-size: 11px;
            }}
            QPushButton:hover {{
                color: {COLORS['danger']};
            }}
        """)
        remove_btn.clicked.connect(lambda: self._on_remove_clicked(symbol))
        row_layout.addWidget(remove_btn)

        row.mousePressEvent = lambda event: self._select_symbol(symbol)

        return row

    # ------------------------------------------------------------------
    def _on_add_clicked(self):
        raw_text = self._input.text().strip().upper()
        self._error_label.setVisible(False)

        if not raw_text:
            return

        # Normalizzazione minima: se l'utente scrive solo "BTC" senza
        # suffisso, assumiamo la coppia con USDT (la convenzione usata
        # in tutta l'app per i best/worst e i grafici).
        symbol = raw_text if raw_text.endswith("USDT") else f"{raw_text}USDT"

        if symbol in self._symbols:
            self._error_label.setText(f"{symbol} è già nella watchlist.")
            self._error_label.setVisible(True)
            return

        self._symbols.append(symbol)
        save_watchlist(self._symbols)
        self._input.clear()
        self._refresh_rows()
        self._select_symbol(symbol)
        self.watchlist_changed.emit(list(self._symbols))

    def _on_remove_clicked(self, symbol: str):
        if symbol in self._symbols:
            self._symbols.remove(symbol)
            save_watchlist(self._symbols)
            self._refresh_rows()

            if self._selected_symbol == symbol:
                self._selected_symbol = None
                if self._symbols:
                    self._select_symbol(self._symbols[0])

            self.watchlist_changed.emit(list(self._symbols))

    def _select_symbol(self, symbol: str):
        previous_symbol = self._selected_symbol
        self._selected_symbol = symbol
        self._update_row_highlight(previous_symbol)
        self._update_row_highlight(symbol)
        self.symbol_selected.emit(symbol)

    def _update_row_highlight(self, symbol: Optional[str]):
        """Aggiorna solo lo stile della riga corrispondente al simbolo
        indicato, senza ricreare il widget. Usato per evidenziare la
        selezione senza il rischio di ricostruire una riga mentre il
        suo stesso gestore di click (mousePressEvent) è ancora in
        esecuzione (problema che si avrebbe chiamando _refresh_rows()
        da dentro _select_symbol)."""
        if symbol is None:
            return
        row_widget = self._row_widgets.get(symbol)
        if row_widget is None:
            return
        is_selected = symbol == self._selected_symbol
        row_widget.setStyleSheet(f"""
            QFrame {{
                background-color: {COLORS['bg_active'] if is_selected else 'transparent'};
                border-radius: 6px;
            }}
            QFrame:hover {{
                background-color: {COLORS['bg_hover']};
            }}
        """)

    # ------------------------------------------------------------------
    def get_symbols(self) -> list:
        return list(self._symbols)

    @staticmethod
    def _format_symbol(symbol: str) -> str:
        if symbol.endswith("USDT"):
            base = symbol[: -len("USDT")]
            return f"{base}/USDT"
        return symbol
