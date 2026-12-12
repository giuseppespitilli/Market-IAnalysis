"""
main_window.py
---------------
Finestra principale dell'applicazione. Assembla:

  - Sidebar (sinistra)             -> ui/sidebar.py
  - Stack delle pagine (centro)    -> ui/pages/*.py
  - Status bar (in basso)          -> ui/status_bar.py

Layout generale:

    +-------------+--------------------------------+
    |             |                                |
    |   SIDEBAR   |     PAGINA CORRENTE (stack)     |
    |             |                                |
    +-------------+--------------------------------+
    |           STATUS BAR (tutta la larghezza)     |
    +------------------------------------------------+

La sidebar occupa tutta l'altezza della finestra (incluso lo spazio
della status bar, secondo la richiesta originale di un frame a sinistra
distinto), mentre la status bar si estende solo sotto la zona centrale.
"""

from PySide6.QtWidgets import (
    QMainWindow,
    QWidget,
    QHBoxLayout,
    QVBoxLayout,
    QStackedWidget,
)

from styles.theme import COLORS, get_main_stylesheet
from ui.sidebar import Sidebar
from ui.status_bar import StatusBar
from core.app_state import app_state

from datetime import datetime

from ui.pages.dashboard_page import DashboardPage
from ui.pages.markets_page import MarketsPage
from ui.pages.historical_data_page import HistoricalDataPage
from ui.pages.analysis_page import AnalysisPage
from ui.pages.models_page import ModelsPage
from ui.pages.strategies_page import StrategiesPage
from ui.pages.backtesting_page import BacktestingPage
from ui.pages.portfolio_page import PortfolioPage
from ui.pages.alerts_page import AlertsPage
from ui.pages.settings_page import SettingsPage


class MainWindow(QMainWindow):

    def __init__(self):
        super().__init__()

        self.setWindowTitle("CryptoTrader")
        self.resize(1280, 800)
        self.setMinimumSize(960, 600)

        self.setStyleSheet(get_main_stylesheet())

        self._build_layout()
        self._populate_pages()

        # Mostra la dashboard come pagina iniziale.
        self._show_page("dashboard")

    # ------------------------------------------------------------------
    def _build_layout(self):
        central_container = QWidget()
        self.setCentralWidget(central_container)

        root_layout = QHBoxLayout(central_container)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # --- Sidebar (sinistra, tutta l'altezza) ---
        self.sidebar = Sidebar()
        self.sidebar.page_selected.connect(self._show_page)
        root_layout.addWidget(self.sidebar)

        # --- Colonna destra: pagina corrente sopra, status bar sotto ---
        right_column = QWidget()
        right_layout = QVBoxLayout(right_column)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(0)

        self.page_stack = QStackedWidget()
        self.page_stack.setStyleSheet(f"background-color: {COLORS['bg_primary']};")
        right_layout.addWidget(self.page_stack, stretch=1)

        self.status_bar_widget = StatusBar()
        right_layout.addWidget(self.status_bar_widget)

        root_layout.addWidget(right_column, stretch=1)

    # ------------------------------------------------------------------
    def _populate_pages(self):
        """Crea le pagine e le registra nello stack, mantenendo una mappa
        page_key -> indice nello stack per la navigazione."""
        self._page_indices = {}

        self.dashboard_page = DashboardPage()
        self.markets_page = MarketsPage()
        self.settings_page = SettingsPage()

        pages = [
            ("dashboard", self.dashboard_page),
            ("markets", self.markets_page),
            ("historical_data", HistoricalDataPage()),
            ("analysis", AnalysisPage()),
            ("models", ModelsPage()),
            ("strategies", StrategiesPage()),
            ("backtesting", BacktestingPage()),
            ("portfolio", PortfolioPage()),
            ("alerts", AlertsPage()),
            ("settings", self.settings_page),
        ]

        for page_key, page_widget in pages:
            index = self.page_stack.addWidget(page_widget)
            self._page_indices[page_key] = index

        self.dashboard_page.connection_established.connect(self._on_connection_established)
        self.dashboard_page.connection_lost.connect(self._on_connection_lost)

        # Quando l'utente cambia il toggle "variazione 1h" nelle
        # Impostazioni, la pagina Mercati aggiorna subito la visibilità
        # della relativa sezione, senza bisogno di essere ricaricata.
        self.settings_page.hourly_change_preference_changed.connect(
            lambda _is_enabled: self.markets_page.refresh_hourly_section_visibility()
        )

    # ------------------------------------------------------------------
    def _on_connection_established(self, client, snapshot):
        app_state.set_connected(client, snapshot)

        self.status_bar_widget.set_connection_status(True)
        self.status_bar_widget.set_balance(f"{snapshot.total_balance_usdt:.2f} USDT")
        self.status_bar_widget.set_last_update(datetime.now().strftime("%H:%M:%S"))

    def _on_connection_lost(self):
        app_state.set_disconnected()
        self.status_bar_widget.set_connection_status(False)

    # ------------------------------------------------------------------
    def _show_page(self, page_key: str):
        index = self._page_indices.get(page_key)
        if index is not None:
            self.page_stack.setCurrentIndex(index)
