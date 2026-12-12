"""
markets_page.py
----------------
Pagina Mercati: panoramica del mercato e analisi di una coppia
selezionata.

Layout:
  - Riga superiore: Top Gainers / Top Losers (24h, tutte le coppie
    USDT del mercato Spot), con pulsante "Aggiorna" manuale.
  - Riga centrale: grafico a candele della coppia selezionata (con
    SMA/EMA sovrapposte e selezione dell'intervallo temporale) +
    watchlist editabile a destra.
  - Riga inferiore: placeholder per news/sentiment, da implementare
    in un secondo momento.

Tutte le chiamate di rete passano da worker in background (stesso
pattern già usato altrove nell'app), così l'interfaccia non si blocca.
La variazione 1h sulla watchlist è opzionale e disattivata di default
(si attiva da Impostazioni), per restare leggeri sulle API Binance.
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QVBoxLayout,
    QLabel,
    QPushButton,
    QFrame,
    QComboBox,
)

from binance.client import Client

from styles.theme import COLORS
from ui.pages.base_page import BasePage
from ui.widgets.movers_table_widget import MoversTableWidget
from ui.widgets.watchlist_widget import WatchlistWidget
from ui.widgets.candlestick_chart_widget import CandlestickChartWidget

from core.app_state import app_state
from core.preferences_manager import load_preferences
from core.rate_limiter import rate_limiter
from core.market_workers import (
    create_market_overview_controller,
    create_candles_controller,
    create_short_term_controller,
)

# Numero di righe mostrate in ciascuna tabella Top Gainers / Top Losers.
TOP_MOVERS_COUNT = 8

# Intervalli disponibili per il grafico a candele: (etichetta mostrata, costante Binance)
CHART_INTERVALS = [
    ("1 minuto", Client.KLINE_INTERVAL_1MINUTE),
    ("5 minuti", Client.KLINE_INTERVAL_5MINUTE),
    ("15 minuti", Client.KLINE_INTERVAL_15MINUTE),
    ("1 ora", Client.KLINE_INTERVAL_1HOUR),
    ("4 ore", Client.KLINE_INTERVAL_4HOUR),
    ("1 giorno", Client.KLINE_INTERVAL_1DAY),
]

DEFAULT_INTERVAL_INDEX = 3  # "1 ora"


class MarketsPage(BasePage):

    def __init__(self, parent=None):
        super().__init__(
            title="Mercati",
            subtitle="Grafici di prezzo e indicatori tecnici in tempo reale.",
            parent=parent,
        )

        self._overview_controller = None
        self._candles_controller = None
        self._current_symbol = None

        self._build_content()

        # Avviamo subito il primo caricamento della panoramica 24h:
        # è una chiamata leggera e pubblica, non richiede connessione
        # autenticata, quindi possiamo farla appena la pagina è creata.
        self._refresh_market_overview()

    # ------------------------------------------------------------------
    # Costruzione layout
    # ------------------------------------------------------------------
    def _build_content(self):
        container = QFrame()
        outer_layout = QVBoxLayout(container)
        outer_layout.setContentsMargins(0, 0, 0, 0)
        outer_layout.setSpacing(18)

        outer_layout.addLayout(self._build_movers_section())
        outer_layout.addLayout(self._build_chart_and_watchlist_section(), stretch=1)
        outer_layout.addWidget(self._build_news_placeholder())

        self.add_content_widget(container)

    def _build_movers_section(self) -> QVBoxLayout:
        section_layout = QVBoxLayout()
        section_layout.setSpacing(8)

        header_row = QHBoxLayout()
        self._overview_status_label = QLabel("Caricamento panoramica di mercato...")
        self._overview_status_label.setStyleSheet(f"""
            color: {COLORS['text_secondary']};
            font-size: 12px;
        """)
        header_row.addWidget(self._overview_status_label)
        header_row.addStretch(1)

        self._overview_refresh_btn = QPushButton("Aggiorna panoramica")
        self._overview_refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._overview_refresh_btn.setFixedHeight(30)
        self._overview_refresh_btn.setStyleSheet(self._secondary_button_stylesheet())
        self._overview_refresh_btn.clicked.connect(self._refresh_market_overview)
        header_row.addWidget(self._overview_refresh_btn)

        section_layout.addLayout(header_row)

        tables_row = QHBoxLayout()
        tables_row.setSpacing(16)

        self._gainers_table = MoversTableWidget("Top Gainers (24h)", positive_color=True, row_count=TOP_MOVERS_COUNT)
        self._losers_table = MoversTableWidget("Top Losers (24h)", positive_color=False, row_count=TOP_MOVERS_COUNT)

        tables_row.addWidget(self._gainers_table)
        tables_row.addWidget(self._losers_table)

        section_layout.addLayout(tables_row)

        return section_layout

    def _build_chart_and_watchlist_section(self) -> QHBoxLayout:
        row_layout = QHBoxLayout()
        row_layout.setSpacing(16)

        # --- Colonna grafico ---
        chart_column = QVBoxLayout()
        chart_column.setSpacing(8)

        chart_header = QHBoxLayout()

        self._chart_title_label = QLabel("Seleziona una coppia dalla watchlist")
        self._chart_title_label.setStyleSheet(f"""
            color: {COLORS['text_primary']};
            font-size: 13px;
            font-weight: 600;
        """)
        chart_header.addWidget(self._chart_title_label)
        chart_header.addStretch(1)

        self._interval_combo = QComboBox()
        for label, _ in CHART_INTERVALS:
            self._interval_combo.addItem(label)
        self._interval_combo.setCurrentIndex(DEFAULT_INTERVAL_INDEX)
        self._interval_combo.setStyleSheet(f"""
            QComboBox {{
                background-color: {COLORS['bg_elevated']};
                border: 1px solid {COLORS['border']};
                border-radius: 6px;
                padding: 4px 8px;
                color: {COLORS['text_primary']};
                font-size: 12px;
            }}
        """)
        self._interval_combo.currentIndexChanged.connect(self._on_interval_changed)
        chart_header.addWidget(self._interval_combo)

        chart_column.addLayout(chart_header)

        self._chart_status_label = QLabel("")
        self._chart_status_label.setWordWrap(True)
        self._chart_status_label.setStyleSheet(f"""
            color: {COLORS['text_secondary']};
            font-size: 11.5px;
        """)
        chart_column.addWidget(self._chart_status_label)

        self._chart_widget = CandlestickChartWidget()
        self._chart_widget.setMinimumHeight(420)
        chart_column.addWidget(self._chart_widget, stretch=1)

        row_layout.addLayout(chart_column, stretch=3)

        # --- Colonna watchlist ---
        watchlist_frame = QFrame()
        watchlist_frame.setStyleSheet(f"""
            QFrame {{
                background-color: {COLORS['bg_elevated']};
                border: 1px solid {COLORS['border']};
                border-radius: 8px;
            }}
        """)
        watchlist_frame.setMinimumWidth(220)
        watchlist_layout = QVBoxLayout(watchlist_frame)
        watchlist_layout.setContentsMargins(14, 14, 14, 14)

        self._watchlist_widget = WatchlistWidget()
        self._watchlist_widget.symbol_selected.connect(self._on_symbol_selected)
        self._watchlist_widget.watchlist_changed.connect(self._on_watchlist_changed)
        watchlist_layout.addWidget(self._watchlist_widget)

        self._hourly_section_label = QLabel("")
        self._hourly_section_label.setWordWrap(True)
        self._hourly_section_label.setStyleSheet(f"""
            color: {COLORS['text_secondary']};
            font-size: 11px;
            margin-top: 4px;
        """)
        watchlist_layout.addWidget(self._hourly_section_label)

        self._hourly_refresh_btn = QPushButton("Aggiorna variazione 1h")
        self._hourly_refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._hourly_refresh_btn.setFixedHeight(28)
        self._hourly_refresh_btn.setStyleSheet(self._secondary_button_stylesheet())
        self._hourly_refresh_btn.clicked.connect(self._refresh_hourly_changes)
        watchlist_layout.addWidget(self._hourly_refresh_btn)

        self.refresh_hourly_section_visibility()

        row_layout.addWidget(watchlist_frame, stretch=1)

        return row_layout

    def _build_news_placeholder(self) -> QFrame:
        frame = QFrame()
        frame.setStyleSheet(f"""
            QFrame {{
                background-color: {COLORS['bg_elevated']};
                border: 1px solid {COLORS['border']};
                border-radius: 8px;
            }}
        """)
        frame.setFixedHeight(90)

        layout = QVBoxLayout(frame)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(4)

        title = QLabel("News & Sentiment")
        title.setStyleSheet(f"""
            color: {COLORS['text_primary']};
            font-size: 13px;
            font-weight: 600;
        """)
        layout.addWidget(title)

        placeholder = QLabel(
            "Sezione in arrivo: notizie di mercato e analisi del sentiment."
        )
        placeholder.setStyleSheet(f"""
            color: {COLORS['text_disabled']};
            font-size: 12px;
            font-style: italic;
        """)
        layout.addWidget(placeholder)

        return frame

    # ------------------------------------------------------------------
    # Panoramica 24h (Top Gainers / Top Losers)
    # ------------------------------------------------------------------
    def _refresh_market_overview(self):
        can_refresh = rate_limiter.can_refresh("market_overview")
        if not can_refresh:
            wait_seconds = rate_limiter.seconds_until_next_refresh("market_overview")
            self._overview_status_label.setText(
                f"Attendi ancora {wait_seconds:.0f}s prima di aggiornare di nuovo."
            )
            return

        self._overview_refresh_btn.setEnabled(False)
        self._overview_status_label.setText("Caricamento panoramica di mercato...")

        raw_client = app_state.binance_client.get_raw_client() if app_state.is_connected else None

        self._overview_controller = create_market_overview_controller(raw_client, parent=self)
        self._overview_controller.succeeded.connect(self._on_overview_succeeded)
        self._overview_controller.failed.connect(self._on_overview_failed)
        self._overview_controller.start()

        rate_limiter.mark_refreshed("market_overview")

    def _on_overview_succeeded(self, tickers):
        self._overview_refresh_btn.setEnabled(True)

        # Filtriamo solo le coppie quotate in USDT: sono la grande
        # maggioranza dei volumi reali e evitano di mostrare duplicati
        # dello stesso movimento su quote asset diversi (BTC, BNB, ecc.).
        usdt_tickers = [t for t in tickers if t.symbol.endswith("USDT")]

        sorted_by_change = sorted(usdt_tickers, key=lambda t: t.price_change_percent, reverse=True)
        gainers = sorted_by_change[:TOP_MOVERS_COUNT]
        losers = list(reversed(sorted_by_change[-TOP_MOVERS_COUNT:]))

        self._gainers_table.set_rows(gainers)
        self._losers_table.set_rows(losers)

        self._overview_status_label.setText(
            f"{len(usdt_tickers)} coppie USDT analizzate. Aggiornato."
        )

    def _on_overview_failed(self, message: str):
        self._overview_refresh_btn.setEnabled(True)
        self._overview_status_label.setText(message)

    # ------------------------------------------------------------------
    # Grafico a candele
    # ------------------------------------------------------------------
    def _on_symbol_selected(self, symbol: str):
        self._current_symbol = symbol
        self._chart_title_label.setText(self._format_symbol(symbol))
        self._load_candles()

    def _on_interval_changed(self, index: int):
        if self._current_symbol is not None:
            self._load_candles()

    def _load_candles(self):
        if self._current_symbol is None:
            return

        interval_index = self._interval_combo.currentIndex()
        _, interval_value = CHART_INTERVALS[interval_index]

        self._chart_status_label.setText("Caricamento candele...")

        raw_client = app_state.binance_client.get_raw_client() if app_state.is_connected else None

        self._candles_controller = create_candles_controller(
            raw_client, self._current_symbol, interval_value, limit=200, parent=self
        )
        self._candles_controller.succeeded.connect(self._on_candles_succeeded)
        self._candles_controller.failed.connect(self._on_candles_failed)
        self._candles_controller.start()

    def _on_candles_succeeded(self, candles):
        self._chart_widget.set_candles(candles)

        if candles:
            self._chart_status_label.setText(
                f"{len(candles)} candele caricate. Usa la legenda sopra il "
                f"grafico per attivare/disattivare gli indicatori."
            )
        else:
            self._chart_status_label.setText("Nessuna candela disponibile per questa coppia/intervallo.")

    def _on_candles_failed(self, message: str):
        self._chart_status_label.setText(message)

    # ------------------------------------------------------------------
    # Variazione 1h (opzionale, solo watchlist)
    # ------------------------------------------------------------------
    def refresh_hourly_section_visibility(self):
        preferences = load_preferences()
        is_enabled = bool(preferences.get("enable_hourly_change", False))

        self._hourly_refresh_btn.setVisible(is_enabled)
        if is_enabled:
            self._hourly_section_label.setText(
                "Variazione 1h disponibile per le coppie in watchlist."
            )
        else:
            self._hourly_section_label.setText(
                "Variazione 1h disattivata (attivabile da Impostazioni)."
            )

    def _refresh_hourly_changes(self):
        symbols = self._watchlist_widget.get_symbols()
        if not symbols:
            self._hourly_section_label.setText("Aggiungi almeno una coppia alla watchlist.")
            return

        can_refresh = rate_limiter.can_refresh("watchlist_1h")
        if not can_refresh:
            wait_seconds = rate_limiter.seconds_until_next_refresh("watchlist_1h")
            self._hourly_section_label.setText(
                f"Attendi ancora {wait_seconds:.0f}s prima di aggiornare di nuovo "
                f"(protezione contro troppe richieste)."
            )
            return

        if not rate_limiter.is_weight_safe():
            self._hourly_section_label.setText(
                "Limite di sicurezza sulle chiamate API raggiunto. Riprova più tardi."
            )
            return

        self._hourly_refresh_btn.setEnabled(False)
        self._hourly_section_label.setText("Calcolo variazione 1h in corso...")

        raw_client = app_state.binance_client.get_raw_client() if app_state.is_connected else None

        self._hourly_controller = create_short_term_controller(raw_client, symbols, parent=self)
        self._hourly_controller.succeeded.connect(self._on_hourly_succeeded)
        self._hourly_controller.failed.connect(self._on_hourly_failed)
        self._hourly_controller.start()

        rate_limiter.mark_refreshed("watchlist_1h")

    def _on_hourly_succeeded(self, changes):
        self._hourly_refresh_btn.setEnabled(True)

        if not changes:
            self._hourly_section_label.setText(
                "Nessun dato disponibile per le coppie in watchlist."
            )
            return

        lines = []
        for change in changes:
            symbol_display = self._format_symbol(change.symbol)
            lines.append(f"{symbol_display}: {change.change_percent:+.2f}%")

        self._hourly_section_label.setText(" · ".join(lines))

    def _on_hourly_failed(self, message: str):
        self._hourly_refresh_btn.setEnabled(True)
        self._hourly_section_label.setText(message)

    def _on_watchlist_changed(self, symbols: list):
        # Se la sezione 1h è attiva, un cambio di watchlist invalida i
        # dati mostrati finora (potrebbero riferirsi a coppie rimosse):
        # azzeriamo il messaggio e lasciamo che l'utente prema di nuovo
        # il pulsante per ricalcolare, invece di lanciare automaticamente
        # un'altra chiamata API a ogni singola modifica della lista.
        preferences = load_preferences()
        if bool(preferences.get("enable_hourly_change", False)):
            self._hourly_section_label.setText(
                "Watchlist modificata: premi 'Aggiorna variazione 1h' per i nuovi dati."
            )

    # ------------------------------------------------------------------
    def _secondary_button_stylesheet(self) -> str:
        return f"""
            QPushButton {{
                background-color: transparent;
                color: {COLORS['text_secondary']};
                border: 1px solid {COLORS['border']};
                border-radius: 6px;
                padding: 4px 12px;
                font-size: 12px;
            }}
            QPushButton:hover {{
                background-color: {COLORS['bg_hover']};
                color: {COLORS['text_primary']};
            }}
            QPushButton:disabled {{
                color: {COLORS['text_disabled']};
            }}
        """

    @staticmethod
    def _format_symbol(symbol: str) -> str:
        if symbol.endswith("USDT"):
            base = symbol[: -len("USDT")]
            return f"{base}/USDT"
        return symbol
