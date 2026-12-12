"""
historical_data_page.py
---------------------------
Pagina per la gestione dei dataset storici di candele usati come base
per feature engineering e modelli previsionali (e, più in generale,
per qualunque analisi storica).

Mostra una tabella di stato (asset, timeframe, dal, al, candele,
ultimo aggiornamento) letta dall'indice locale (core.market_data_store),
e permette di:
  - aggiungere un nuovo asset da scaricare, su tutti i timeframe
    supportati (1m, 15m, 1h, 4h, 1d)
  - aggiornare in modo incrementale tutti i dataset già presenti
  - vedere il progresso del download in corso

Il download può richiedere minuti (specialmente al primo utilizzo, con
1m/15m su più asset): gira sempre in background tramite
HistoricalDownloadController, mai nel thread della UI.
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout, QVBoxLayout, QLabel, QPushButton, QFrame,
    QTableWidget, QTableWidgetItem, QHeaderView, QAbstractItemView,
    QLineEdit, QProgressBar, QMessageBox,
)

from styles.theme import COLORS
from ui.pages.base_page import BasePage

from core.app_state import app_state
from core.market_data_store import list_dataset_info, MARKET_DATA_DIR
from core.historical_data_downloader import SUPPORTED_TIMEFRAMES
from core.historical_download_worker import HistoricalDownloadController
from core.watchlist_manager import load_watchlist


COL_SYMBOL = 0
COL_TIMEFRAME = 1
COL_FIRST_DATE = 2
COL_LAST_DATE = 3
COL_CANDLE_COUNT = 4
COL_LAST_UPDATED = 5

COLUMN_HEADERS = ["Asset", "Timeframe", "Dal", "Al", "Candele", "Ultimo aggiornamento"]


class HistoricalDataPage(BasePage):

    def __init__(self, parent=None):
        super().__init__(
            title="Dati Storici",
            subtitle="Raccolta e aggiornamento dei dati storici usati per analisi e modelli previsionali.",
            parent=parent,
        )

        self._download_controller = None
        self._completed_count = 0
        self._total_requests = 0

        self._build_content()
        self._refresh_table()

    # ------------------------------------------------------------------
    def _build_content(self):
        container = QFrame()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)

        layout.addLayout(self._build_top_row())
        layout.addLayout(self._build_add_asset_row())

        self._status_label = QLabel("")
        self._status_label.setWordWrap(True)
        self._status_label.setStyleSheet(f"color: {COLORS['text_secondary']}; font-size: 12px;")
        layout.addWidget(self._status_label)

        self._progress_bar = QProgressBar()
        self._progress_bar.setVisible(False)
        self._progress_bar.setTextVisible(True)
        self._progress_bar.setStyleSheet(f"""
            QProgressBar {{
                background-color: {COLORS['bg_elevated']};
                border: 1px solid {COLORS['border']};
                border-radius: 6px;
                text-align: center;
                color: {COLORS['text_primary']};
                height: 22px;
            }}
            QProgressBar::chunk {{
                background-color: {COLORS['accent']};
                border-radius: 6px;
            }}
        """)
        layout.addWidget(self._progress_bar)

        self._table = self._build_table()
        layout.addWidget(self._table, stretch=1)

        self.add_content_widget(container)

    def _build_top_row(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(10)

        info_label = QLabel(
            f"Dati salvati in: {MARKET_DATA_DIR}"
        )
        info_label.setStyleSheet(f"color: {COLORS['text_disabled']}; font-size: 11px;")
        row.addWidget(info_label)
        row.addStretch(1)

        self._update_all_btn = QPushButton("Aggiorna tutto (incrementale)")
        self._update_all_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._update_all_btn.setStyleSheet(self._primary_button_stylesheet())
        self._update_all_btn.clicked.connect(self._on_update_all_clicked)
        row.addWidget(self._update_all_btn)

        return row

    def _build_add_asset_row(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(10)

        row.addWidget(QLabel("Aggiungi asset:"))

        self._new_symbol_input = QLineEdit()
        self._new_symbol_input.setPlaceholderText("Es. BTCUSDT")
        self._new_symbol_input.setFixedWidth(160)
        self._new_symbol_input.setStyleSheet(f"""
            QLineEdit {{
                background-color: {COLORS['bg_elevated']};
                border: 1px solid {COLORS['border']};
                border-radius: 6px;
                padding: 6px 8px;
                color: {COLORS['text_primary']};
                font-size: 12.5px;
            }}
            QLineEdit:focus {{
                border: 1px solid {COLORS['accent']};
            }}
        """)
        self._new_symbol_input.returnPressed.connect(self._on_add_asset_clicked)
        row.addWidget(self._new_symbol_input)

        add_btn = QPushButton(f"Scarica ({', '.join(SUPPORTED_TIMEFRAMES)})")
        add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        add_btn.setStyleSheet(self._secondary_button_stylesheet())
        add_btn.clicked.connect(self._on_add_asset_clicked)
        row.addWidget(add_btn)

        watchlist_btn = QPushButton("Aggiungi tutta la watchlist")
        watchlist_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        watchlist_btn.setStyleSheet(self._secondary_button_stylesheet())
        watchlist_btn.clicked.connect(self._on_add_watchlist_clicked)
        row.addWidget(watchlist_btn)

        row.addStretch(1)
        return row

    def _build_table(self) -> QTableWidget:
        table = QTableWidget(0, len(COLUMN_HEADERS))
        table.setHorizontalHeaderLabels(COLUMN_HEADERS)
        table.verticalHeader().setVisible(False)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        table.setShowGrid(False)
        for col in range(len(COLUMN_HEADERS)):
            table.horizontalHeader().setSectionResizeMode(col, QHeaderView.ResizeMode.Stretch)

        header_height = 32
        row_height = 28
        table.verticalHeader().setDefaultSectionSize(row_height)
        table.setMinimumHeight(header_height + row_height * 10 + 4)

        table.setStyleSheet(f"""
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
                padding: 8px;
                font-size: 11px;
            }}
            QTableWidget::item {{
                padding: 6px;
                color: {COLORS['text_primary']};
                font-size: 12px;
            }}
        """)
        return table

    # ------------------------------------------------------------------
    # Popolamento tabella dall'indice locale
    # ------------------------------------------------------------------
    def _refresh_table(self):
        datasets = list_dataset_info()

        self._table.setRowCount(len(datasets))
        for row, dataset in enumerate(datasets):
            self._set_row(
                row,
                symbol=dataset.symbol,
                timeframe=dataset.timeframe,
                first_date=self._format_date(dataset.first_open_time),
                last_date=self._format_date(dataset.last_open_time),
                candle_count=f"{dataset.candle_count:,}",
                last_updated=self._format_datetime(dataset.last_updated),
            )

        if not datasets:
            self._status_label.setText(
                "Nessun dataset scaricato ancora. Aggiungi un asset per iniziare."
            )

    def _set_row(self, row, symbol, timeframe, first_date, last_date, candle_count, last_updated):
        values = [symbol, timeframe, first_date, last_date, candle_count, last_updated]
        for col, text in enumerate(values):
            item = QTableWidgetItem(text)
            item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self._table.setItem(row, col, item)

    @staticmethod
    def _format_date(dt) -> str:
        if dt is None:
            return "—"
        return dt.strftime("%d/%m/%Y")

    @staticmethod
    def _format_datetime(dt) -> str:
        if dt is None:
            return "—"
        return dt.strftime("%d/%m/%Y %H:%M")

    # ------------------------------------------------------------------
    # Azioni
    # ------------------------------------------------------------------
    def _on_add_asset_clicked(self):
        symbol = self._new_symbol_input.text().strip().upper()
        if not symbol:
            return

        if not symbol.endswith("USDT"):
            symbol = f"{symbol}USDT"

        self._new_symbol_input.clear()
        self._start_download([(symbol, timeframe, None) for timeframe in SUPPORTED_TIMEFRAMES])

    def _on_add_watchlist_clicked(self):
        symbols = load_watchlist()
        if not symbols:
            QMessageBox.information(
                self, "Watchlist vuota",
                "La tua watchlist (pagina Mercati) non contiene ancora coppie.",
            )
            return

        requests = [
            (symbol, timeframe, None)
            for symbol in symbols
            for timeframe in SUPPORTED_TIMEFRAMES
        ]
        self._start_download(requests)

    def _on_update_all_clicked(self):
        datasets = list_dataset_info()
        if not datasets:
            self._status_label.setText("Nessun dataset esistente da aggiornare.")
            return

        requests = [(d.symbol, d.timeframe, None) for d in datasets]
        self._start_download(requests)

    def _start_download(self, requests):
        if not requests:
            return

        raw_client = app_state.binance_client.get_raw_client() if app_state.is_connected else None

        self._update_all_btn.setEnabled(False)
        self._progress_bar.setVisible(True)
        self._progress_bar.setRange(0, len(requests))
        self._progress_bar.setValue(0)
        self._completed_count = 0
        self._total_requests = len(requests)

        self._status_label.setText(f"Avvio download/aggiornamento di {len(requests)} dataset...")

        self._download_controller = HistoricalDownloadController(raw_client, requests, parent=self)
        self._download_controller.item_progress.connect(self._on_item_progress)
        self._download_controller.item_finished.connect(self._on_item_finished)
        self._download_controller.all_finished.connect(self._on_all_finished)
        self._download_controller.start()

    def _on_item_progress(self, symbol: str, timeframe: str, candle_count: int):
        self._status_label.setText(
            f"Download in corso: {symbol} {timeframe} — {candle_count:,} candele scaricate finora "
            f"({self._completed_count}/{self._total_requests} completati)..."
        )

    def _on_item_finished(self, result):
        self._completed_count += 1
        self._progress_bar.setValue(self._completed_count)

        if not result.success:
            self._status_label.setText(f"{result.symbol} {result.timeframe}: {result.message}")
        else:
            self._status_label.setText(
                f"{result.symbol} {result.timeframe}: {result.message} "
                f"(totale {result.total_candle_count:,} candele)"
            )

        # Aggiorniamo la tabella man mano, non solo a fine batch: con
        # molte combinazioni asset+timeframe in coda, vedere la tabella
        # popolarsi progressivamente è un riscontro più rassicurante
        # di una tabella ferma per minuti e poi aggiornata di colpo.
        self._refresh_table()

    def _on_all_finished(self):
        self._update_all_btn.setEnabled(True)
        self._progress_bar.setVisible(False)
        self._status_label.setText(
            f"Completato: {self._completed_count}/{self._total_requests} dataset elaborati."
        )

    # ------------------------------------------------------------------
    def _primary_button_stylesheet(self) -> str:
        return f"""
            QPushButton {{
                background-color: {COLORS['accent']};
                color: white;
                border: none;
                border-radius: 6px;
                padding: 7px 16px;
                font-weight: 600;
                font-size: 12.5px;
            }}
            QPushButton:hover {{
                background-color: {COLORS['accent_hover']};
            }}
            QPushButton:disabled {{
                background-color: {COLORS['bg_hover']};
                color: {COLORS['text_disabled']};
            }}
        """

    def _secondary_button_stylesheet(self) -> str:
        return f"""
            QPushButton {{
                background-color: transparent;
                color: {COLORS['text_secondary']};
                border: 1px solid {COLORS['border']};
                border-radius: 6px;
                padding: 6px 14px;
                font-size: 12.5px;
            }}
            QPushButton:hover {{
                background-color: {COLORS['bg_hover']};
                color: {COLORS['text_primary']};
            }}
            QPushButton:disabled {{
                color: {COLORS['text_disabled']};
            }}
        """
