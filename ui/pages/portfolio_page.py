"""
portfolio_page.py
-------------------
Composizione del portfolio Spot (incluse le posizioni Simple Earn
flessibile, asset con prefisso "LD"): tabella con asset/origine/
quantità/valore USDT/valore EUR/percentuale/variazioni temporali, più
grafico a torta della composizione e grafico storico del valore totale.

Aggiornamento principale (saldo + prezzi correnti) solo manuale
(pulsante "Aggiorna"). La variazione 24h è ottenuta gratuitamente dal
ticker di mercato (già usato dalla pagina Mercati), senza chiamate
aggiuntive. Le variazioni 1h e 1 settimana richiedono una chiamata per
ogni asset posseduto: sono quindi calcolate solo su richiesta manuale
esplicita, protette dallo stesso rate limiter usato altrove nell'app.

Ad ogni aggiornamento riuscito del portfolio, un punto storico (valore
totale USDT/EUR) viene registrato automaticamente (vedi
core.portfolio_history): non è uno storico retroattivo (Binance non
lo offre), ma si accumula da ora in avanti.

Stati gestiti:
  - Non connesso a Binance: messaggio + nessun dato
  - Caricamento in corso: pulsante disabilitato, messaggio di attesa
  - Dati caricati: tabella + grafici + totale + eventuali avvisi su
    asset "non quotati" che non è stato possibile valutare
  - Errore: messaggio con il dettaglio dell'errore
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QVBoxLayout,
    QLabel,
    QPushButton,
    QFrame,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
    QAbstractItemView,
)

from styles.theme import COLORS, PIE_CHART_PALETTE
from ui.pages.base_page import BasePage
from ui.widgets.pie_chart_widget import PieChartWidget
from ui.widgets.portfolio_history_widget import PortfolioHistoryWidget

from core.app_state import app_state
from core.portfolio_worker import PortfolioController
from core.portfolio_history import load_history
from core.rate_limiter import rate_limiter
from core.market_workers import (
    create_market_overview_controller,
    create_short_term_controller,
    create_weekly_change_controller,
)


DUST_THRESHOLD_USDT = 1.0

# Indici di colonna della tabella, per leggibilità nel resto del file.
COL_COLOR_DOT = 0
COL_ASSET = 1
COL_ORIGIN = 2
COL_QUANTITY = 3
COL_VALUE_USDT = 4
COL_VALUE_EUR = 5
COL_PERCENTAGE = 6
COL_CHANGE_24H = 7
COL_CHANGE_1H = 8
COL_CHANGE_1W = 9

COLUMN_HEADERS = [
    "", "Asset", "Origine", "Quantità", "Valore (USDT)", "Valore (EUR)",
    "% Portfolio", "Var. 24h", "Var. 1h", "Var. 1w",
]


class PortfolioPage(BasePage):

    def __init__(self, parent=None):
        super().__init__(
            title="Portfolio",
            subtitle="Composizione del portfolio e storico delle operazioni.",
            parent=parent,
        )

        self._controller = None
        self._overview_controller = None
        self._short_term_controller = None
        self._weekly_controller = None

        self._is_disconnected_state = True
        self._current_snapshot = None  # ultimo PortfolioSnapshot caricato

        # Variazioni indicizzate per asset (es. "BTC" -> +2.3), popolate
        # separatamente man mano che arrivano: 24h dal market overview,
        # 1h/1w dai controller dedicati su richiesta manuale.
        self._changes_24h = {}
        self._changes_1h = {}
        self._changes_1w = {}

        self._build_content()
        self._show_disconnected_state()

    # ------------------------------------------------------------------
    # Costruzione layout
    # ------------------------------------------------------------------
    def _build_content(self):
        container = QFrame()
        outer_layout = QVBoxLayout(container)
        outer_layout.setContentsMargins(0, 0, 0, 0)
        outer_layout.setSpacing(14)

        outer_layout.addLayout(self._build_top_row())

        self._status_label = QLabel()
        self._status_label.setWordWrap(True)
        self._status_label.setStyleSheet(f"""
            color: {COLORS['text_secondary']};
            font-size: 12.5px;
        """)
        outer_layout.addWidget(self._status_label)

        outer_layout.addLayout(self._build_short_term_row())

        self._short_term_status_label = QLabel("")
        self._short_term_status_label.setWordWrap(True)
        self._short_term_status_label.setStyleSheet(f"""
            color: {COLORS['text_secondary']};
            font-size: 11.5px;
        """)
        outer_layout.addWidget(self._short_term_status_label)

        # --- Riga principale: tabella a sinistra, torta a destra ---
        # La torta ora occupa molto meno spazio (stretch 1 contro 5, più
        # una larghezza massima fissa): la legenda colori è già nella
        # tabella stessa (colonna a pallino), quindi la torta serve solo
        # come riferimento visivo rapido, non deve competere per spazio
        # con la tabella, che contiene l'informazione effettiva.
        main_row = QHBoxLayout()
        main_row.setSpacing(20)

        self._table = self._build_table()
        main_row.addWidget(self._table, stretch=5)

        self._pie_chart = PieChartWidget()
        self._pie_chart.setMaximumWidth(190)
        main_row.addWidget(self._pie_chart, stretch=1)

        outer_layout.addLayout(main_row, stretch=1)

        self._history_widget = PortfolioHistoryWidget()
        outer_layout.addWidget(self._history_widget)

        self.add_content_widget(container)

    def _build_top_row(self) -> QHBoxLayout:
        top_row = QHBoxLayout()
        top_row.setSpacing(14)

        self._refresh_btn = QPushButton("Aggiorna")
        self._refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._refresh_btn.setFixedHeight(34)
        self._refresh_btn.setStyleSheet(self._primary_button_stylesheet())
        self._refresh_btn.clicked.connect(self._on_refresh_clicked)
        top_row.addWidget(self._refresh_btn)

        self._total_label = QLabel()
        self._total_label.setStyleSheet(f"""
            color: {COLORS['text_primary']};
            font-size: 16px;
            font-weight: 600;
        """)
        top_row.addWidget(self._total_label)

        top_row.addStretch(1)
        return top_row

    def _build_short_term_row(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(10)

        self._short_term_btn = QPushButton("Calcola variazione 1h / 1 settimana")
        self._short_term_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._short_term_btn.setFixedHeight(30)
        self._short_term_btn.setStyleSheet(self._secondary_button_stylesheet())
        self._short_term_btn.clicked.connect(self._on_short_term_clicked)
        self._short_term_btn.setEnabled(False)
        row.addWidget(self._short_term_btn)
        row.addStretch(1)
        return row

    def _build_table(self) -> QTableWidget:
        table = QTableWidget(0, len(COLUMN_HEADERS))
        table.setHorizontalHeaderLabels(COLUMN_HEADERS)
        table.verticalHeader().setVisible(False)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        table.setShowGrid(False)

        # La colonna del pallino colorato ha larghezza fissa e stretta
        # (è solo un indicatore visivo, non contenuto testuale): tutte
        # le altre colonne si dividono lo spazio rimanente in parti
        # uguali con Stretch.
        table.horizontalHeader().setSectionResizeMode(COL_COLOR_DOT, QHeaderView.ResizeMode.Fixed)
        table.setColumnWidth(COL_COLOR_DOT, 28)
        for col in range(1, len(COLUMN_HEADERS)):
            table.horizontalHeader().setSectionResizeMode(col, QHeaderView.ResizeMode.Stretch)

        header_height = 32
        row_height = 28
        table.verticalHeader().setDefaultSectionSize(row_height)
        table.setMinimumHeight(header_height + row_height * 8 + 4)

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
    # Stati
    # ------------------------------------------------------------------
    def _show_disconnected_state(self):
        self._is_disconnected_state = True
        self._refresh_btn.setEnabled(False)
        self._short_term_btn.setEnabled(False)
        self._total_label.setText("")
        self._status_label.setText(
            "Connettiti a Binance dalla Dashboard per visualizzare il portfolio."
        )
        self._table.setRowCount(0)
        self._pie_chart.set_slices([])

    def _show_loading_state(self):
        self._is_disconnected_state = False
        self._refresh_btn.setEnabled(False)
        self._refresh_btn.setText("Aggiornamento...")
        self._status_label.setText("Recupero dati del portfolio da Binance...")

    def _show_loaded_state(self, snapshot):
        self._is_disconnected_state = False
        self._refresh_btn.setEnabled(True)
        self._refresh_btn.setText("Aggiorna")
        self._short_term_btn.setEnabled(True)

        eur_note = ""
        if snapshot.eur_usdt_rate is not None:
            eur_note = f"  ·  {snapshot.total_value_eur:,.2f} EUR"
        self._total_label.setText(f"Valore totale: {snapshot.total_value_usdt:,.2f} USDT{eur_note}")

        status_parts = []
        if snapshot.eur_usdt_rate is None:
            status_parts.append(
                "Cambio EUR/USDT non disponibile al momento: i valori in EUR "
                "non sono mostrati."
            )
        if snapshot.dust_value_usdt > 0:
            status_parts.append(
                f"Altri asset minori (sotto {DUST_THRESHOLD_USDT:.0f} USDT ciascuno): "
                f"{snapshot.dust_value_usdt:,.2f} USDT totali."
            )
        if snapshot.unpriced_assets:
            assets_list = ", ".join(snapshot.unpriced_assets)
            status_parts.append(
                f"Non è stato possibile determinare un prezzo per: {assets_list} "
                f"(esclusi dal totale)."
            )
        self._status_label.setText(" ".join(status_parts))

        self._populate_table(snapshot)
        self._populate_pie_chart(snapshot)
        self._refresh_history_chart()

        # La variazione 24h è gratuita (un'unica chiamata su tutto il
        # mercato): la richiediamo automaticamente ad ogni aggiornamento
        # del portfolio, a differenza di 1h/1w che restano manuali.
        self._refresh_24h_changes()

    def _show_error_state(self, message: str):
        self._is_disconnected_state = False
        self._refresh_btn.setEnabled(True)
        self._refresh_btn.setText("Riprova")
        self._status_label.setText(message)

    # ------------------------------------------------------------------
    # Popolamento tabella e grafico a torta
    # ------------------------------------------------------------------
    def _populate_table(self, snapshot):
        self._current_snapshot = snapshot
        row_count = len(snapshot.holdings) + (1 if snapshot.dust_value_usdt > 0 else 0)
        self._table.setRowCount(row_count)

        row = 0
        for index, holding in enumerate(snapshot.holdings):
            color = self._color_for_holding_index(index)
            self._fill_holding_row(row, holding, snapshot, color)
            row += 1

        if snapshot.dust_value_usdt > 0:
            percentage = (
                (snapshot.dust_value_usdt / snapshot.total_value_usdt * 100)
                if snapshot.total_value_usdt > 0
                else 0
            )
            dust_value_eur = (
                snapshot.dust_value_usdt * snapshot.eur_usdt_rate
                if snapshot.eur_usdt_rate is not None
                else None
            )
            self._set_row(
                row,
                color=self._dust_color(),
                asset="Altri asset minori",
                origin="—",
                quantity="—",
                value_usdt=f"{snapshot.dust_value_usdt:,.2f}",
                value_eur=f"{dust_value_eur:,.2f}" if dust_value_eur is not None else "—",
                percentage=f"{percentage:.1f}%",
                change_24h="—",
                change_1h="—",
                change_1w="—",
            )

    def _fill_holding_row(self, row: int, holding, snapshot, color: str):
        percentage = (
            (holding.value_usdt / snapshot.total_value_usdt * 100)
            if snapshot.total_value_usdt > 0
            else 0
        )

        change_24h = self._changes_24h.get(holding.asset)
        change_1h = self._changes_1h.get(holding.asset)
        change_1w = self._changes_1w.get(holding.asset)

        self._set_row(
            row,
            color=color,
            asset=holding.asset,
            origin="Earn" if holding.is_earn else "Spot",
            quantity=f"{holding.quantity:,.6f}".rstrip("0").rstrip("."),
            value_usdt=f"{holding.value_usdt:,.2f}",
            value_eur=f"{holding.value_eur:,.2f}" if snapshot.eur_usdt_rate is not None else "—",
            percentage=f"{percentage:.1f}%",
            change_24h=self._format_change(change_24h),
            change_1h=self._format_change(change_1h),
            change_1w=self._format_change(change_1w),
        )

    @staticmethod
    def _format_change(value) -> str:
        if value is None:
            return "—"
        return f"{value:+.2f}%"

    def _color_for_holding_index(self, index: int) -> str:
        """
        Colore assegnato all'asset in posizione `index` tra gli holdings
        sopra soglia. Stessa identica formula usata sia per il pallino
        in tabella sia per lo spicchio nel grafico a torta (vedi
        _populate_pie_chart), per costruzione: i due non possono
        disallinearsi perché derivano dalla stessa funzione, non da
        due liste di colori mantenute separatamente.

        L'ultimo colore della palette è riservato a "Altri asset
        minori" (vedi _dust_color), quindi qui usiamo la palette
        escluso l'ultimo elemento.
        """
        palette_len = len(PIE_CHART_PALETTE)
        return PIE_CHART_PALETTE[index % (palette_len - 1)]

    @staticmethod
    def _dust_color() -> str:
        return PIE_CHART_PALETTE[-1]

    def _set_row(self, row: int, color: str, asset, origin, quantity, value_usdt, value_eur, percentage, change_24h, change_1h, change_1w):
        from PySide6.QtGui import QColor

        dot_item = QTableWidgetItem("●")
        dot_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        dot_item.setForeground(QColor(color))
        self._table.setItem(row, COL_COLOR_DOT, dot_item)

        values = [asset, origin, quantity, value_usdt, value_eur, percentage, change_24h, change_1h, change_1w]
        for offset, text in enumerate(values):
            col = offset + 1  # +1 perché la colonna 0 è il pallino, già impostata sopra
            item = QTableWidgetItem(text)
            item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

            if col in (COL_CHANGE_24H, COL_CHANGE_1H, COL_CHANGE_1W) and text != "—":
                item.setForeground(self._color_for_change_text(text))

            self._table.setItem(row, col, item)

    def _color_for_change_text(self, text: str):
        from PySide6.QtGui import QColor
        is_negative = text.startswith("-")
        return QColor(COLORS["danger"] if is_negative else COLORS["success"])

    def _populate_pie_chart(self, snapshot):
        slices = []

        for index, holding in enumerate(snapshot.holdings):
            color = self._color_for_holding_index(index)
            slices.append((holding.asset, holding.value_usdt, color))

        if snapshot.dust_value_usdt > 0:
            slices.append(("Altri asset minori", snapshot.dust_value_usdt, self._dust_color()))

        self._pie_chart.set_slices(slices)

    def _refresh_history_chart(self):
        points = load_history(days=90)
        self._history_widget.set_points(points, use_eur=False)

    # ------------------------------------------------------------------
    # Azioni: aggiornamento principale
    # ------------------------------------------------------------------
    def _on_refresh_clicked(self):
        if not app_state.is_connected:
            self._show_disconnected_state()
            return

        self._show_loading_state()

        self._controller = PortfolioController(
            app_state.binance_client,
            dust_threshold_usdt=DUST_THRESHOLD_USDT,
            parent=self,
        )
        self._controller.succeeded.connect(self._on_portfolio_loaded)
        self._controller.failed.connect(self._on_portfolio_failed)
        self._controller.start()

    def _on_portfolio_loaded(self, snapshot):
        # Un nuovo caricamento invalida le variazioni a breve termine
        # calcolate sul portfolio precedente (potrebbero riferirsi ad
        # asset non più posseduti, o asset nel frattempo cambiati di
        # quantità): le azzeriamo, l'utente può ricalcolarle con il
        # pulsante dedicato se vuole.
        self._changes_1h = {}
        self._changes_1w = {}
        self._short_term_status_label.setText("")

        self._show_loaded_state(snapshot)

    def _on_portfolio_failed(self, message: str):
        self._show_error_state(message)

    # ------------------------------------------------------------------
    # Azioni: variazione 24h (automatica, gratuita)
    # ------------------------------------------------------------------
    def _refresh_24h_changes(self):
        raw_client = app_state.binance_client.get_raw_client() if app_state.is_connected else None

        self._overview_controller = create_market_overview_controller(raw_client, parent=self)
        self._overview_controller.succeeded.connect(self._on_24h_changes_succeeded)
        self._overview_controller.failed.connect(self._on_24h_changes_failed)
        self._overview_controller.start()

    def _on_24h_changes_succeeded(self, tickers):
        self._changes_24h = {}
        for ticker in tickers:
            if ticker.symbol.endswith("USDT"):
                asset = ticker.symbol[: -len("USDT")]
                self._changes_24h[asset] = ticker.price_change_percent

        if self._current_snapshot is not None:
            self._populate_table(self._current_snapshot)

    def _on_24h_changes_failed(self, message: str):
        # Fallimento silenzioso (non blocchiamo la visualizzazione del
        # portfolio per questo): la colonna 24h resterà semplicemente
        # vuota ("—") per questo aggiornamento.
        self._short_term_status_label.setText(f"Variazione 24h non disponibile: {message}")

    # ------------------------------------------------------------------
    # Azioni: variazione 1h / 1 settimana (manuale, protetta)
    # ------------------------------------------------------------------
    def _on_short_term_clicked(self):
        if self._current_snapshot is None or not self._current_snapshot.holdings:
            self._short_term_status_label.setText("Nessun asset nel portfolio da analizzare.")
            return

        can_refresh = rate_limiter.can_refresh("portfolio_short_term")
        if not can_refresh:
            wait_seconds = rate_limiter.seconds_until_next_refresh("portfolio_short_term")
            self._short_term_status_label.setText(
                f"Attendi ancora {wait_seconds:.0f}s prima di ricalcolare "
                f"(protezione contro troppe richieste)."
            )
            return

        if not rate_limiter.is_weight_safe():
            self._short_term_status_label.setText(
                "Limite di sicurezza sulle chiamate API raggiunto. Riprova più tardi."
            )
            return

        symbols = [f"{h.asset}USDT" for h in self._current_snapshot.holdings]

        self._short_term_btn.setEnabled(False)
        self._short_term_status_label.setText(
            f"Calcolo variazione 1h e 1 settimana per {len(symbols)} asset..."
        )

        raw_client = app_state.binance_client.get_raw_client() if app_state.is_connected else None

        self._short_term_controller = create_short_term_controller(raw_client, symbols, parent=self)
        self._short_term_controller.succeeded.connect(self._on_1h_changes_succeeded)
        self._short_term_controller.failed.connect(self._on_short_term_failed)
        self._short_term_controller.start()

        rate_limiter.mark_refreshed("portfolio_short_term")

    def _on_1h_changes_succeeded(self, changes):
        self._changes_1h = {
            change.symbol[: -len("USDT")]: change.change_percent
            for change in changes
            if change.symbol.endswith("USDT")
        }

        # Avviamo subito anche il calcolo settimanale, sugli stessi
        # simboli: l'utente ha premuto un solo pulsante per entrambe
        # le finestre temporali, anche se sono due chiamate separate
        # internamente (klines a intervalli diversi).
        if self._current_snapshot is not None:
            symbols = [f"{h.asset}USDT" for h in self._current_snapshot.holdings]
            raw_client = app_state.binance_client.get_raw_client() if app_state.is_connected else None

            self._weekly_controller = create_weekly_change_controller(raw_client, symbols, parent=self)
            self._weekly_controller.succeeded.connect(self._on_1w_changes_succeeded)
            self._weekly_controller.failed.connect(self._on_short_term_failed)
            self._weekly_controller.start()
        else:
            self._short_term_btn.setEnabled(True)

        if self._current_snapshot is not None:
            self._populate_table(self._current_snapshot)

    def _on_1w_changes_succeeded(self, changes):
        self._changes_1w = {
            change.symbol[: -len("USDT")]: change.change_percent
            for change in changes
            if change.symbol.endswith("USDT")
        }

        self._short_term_btn.setEnabled(True)
        self._short_term_status_label.setText("Variazione 1h e 1 settimana aggiornate.")

        if self._current_snapshot is not None:
            self._populate_table(self._current_snapshot)

    def _on_short_term_failed(self, message: str):
        self._short_term_btn.setEnabled(True)
        self._short_term_status_label.setText(message)

    # ------------------------------------------------------------------
    # Override: quando la pagina diventa visibile, se siamo connessi e
    # non abbiamo ancora dati, abilitiamo il pulsante Aggiorna.
    # ------------------------------------------------------------------
    def showEvent(self, event):
        super().showEvent(event)
        if app_state.is_connected and self._is_disconnected_state:
            self._is_disconnected_state = False
            self._refresh_btn.setEnabled(True)
            self._status_label.setText(
                "Premi Aggiorna per caricare i dati del portfolio."
            )

    # ------------------------------------------------------------------
    def _primary_button_stylesheet(self) -> str:
        return f"""
            QPushButton {{
                background-color: {COLORS['accent']};
                color: white;
                border: none;
                border-radius: 6px;
                padding: 6px 16px;
                font-weight: 600;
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
                padding: 4px 14px;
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
