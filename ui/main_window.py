"""
main_window.py
----------------
Finestra principale: sidebar + stack di pagine.
"""

from PySide6.QtWidgets import QMainWindow, QWidget, QHBoxLayout, QStackedWidget
from styles.theme import COLORS
from ui.sidebar import Sidebar
from ui.status_bar import StatusBar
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

    def __init__(self, app_state):
        super().__init__()
        self._app_state = app_state
        self.setWindowTitle("CryptoTrader")
        self.setMinimumSize(1100, 700)
        self._build_ui()
        self._sidebar.set_active("dashboard")

    def _build_ui(self):
        self.setStyleSheet(f"background-color: {COLORS['bg_primary']}; color: {COLORS['text_primary']};")
        central = QWidget()
        self.setCentralWidget(central)
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._sidebar = Sidebar()
        self._sidebar.page_requested.connect(self._on_page_requested)
        root.addWidget(self._sidebar)

        self._stack = QStackedWidget()
        self._stack.setStyleSheet(f"background-color: {COLORS['bg_primary']};")
        root.addWidget(self._stack, stretch=1)

        self._pages = {}
        for key, page in [
            ("dashboard",      DashboardPage(app_state=self._app_state)),
            ("markets",        MarketsPage(app_state=self._app_state)),
            ("historical_data", HistoricalDataPage()),
            ("analysis",       AnalysisPage()),
            ("models",         ModelsPage()),
            ("strategies",     StrategiesPage()),
            ("backtesting",    BacktestingPage()),
            ("portfolio",      PortfolioPage(app_state=self._app_state)),
            ("alerts",         AlertsPage()),
            ("settings",       SettingsPage()),
        ]:
            self._pages[key] = page
            self._stack.addWidget(page)

        self.setStatusBar(StatusBar(app_state=self._app_state))

    def _on_page_requested(self, key: str):
        if key in self._pages:
            self._stack.setCurrentWidget(self._pages[key])
            self._sidebar.set_active(key)
