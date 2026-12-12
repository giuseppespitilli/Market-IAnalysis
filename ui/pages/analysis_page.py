"""
analysis_page.py
-------------------
Pagina per analisi esplorative sui dati storici, distinta sia da
Strategie (configurazione operativa) sia da Backtesting (simulazione
di una strategia configurata): qui si verificano ipotesi prima di
decidere se/come usarle altrove.

Funzionalità: valutazione statistica dei pattern di candele classici
(Hammer, Doji, Engulfing, ecc.) sui dataset già scaricati nella pagina
"Dati Storici". Per ogni pattern mostra: occorrenze, percentuale di
successo CON intervallo di confidenza (metodo di Wilson — vedi
core.pattern_backtester per i dettagli statistici), rendimento medio/
mediano/migliore/peggiore.

Include un filtro opzionale sul volume relativo della candela (rispetto
alla propria media mobile recente), per verificare se un pattern si
comporta diversamente in presenza di volume anomalo.

I risultati possono essere salvati in un piccolo database locale
(core.pattern_statistics_store), per costruire nel tempo una base di
confronto tra asset/pattern/orizzonti diversi.

Tutto il calcolo avviene sul DataFrame già in memoria locale (nessuna
chiamata di rete): può girare anche offline, una volta che i dati
sono stati scaricati.
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout, QVBoxLayout, QLabel, QPushButton, QFrame, QComboBox,
    QTableWidget, QTableWidgetItem, QHeaderView, QAbstractItemView,
    QSpinBox,
)

from styles.theme import COLORS
from ui.pages.base_page import BasePage

from core.market_data_store import list_dataset_info, load_candles_df
from core.pattern_backtester import evaluate_all_patterns
from core.pattern_statistics_store import save_results


COL_PATTERN = 0
COL_DIRECTION = 1
COL_OCCURRENCES = 2
COL_SUCCESS_RATE = 3
COL_AVG_RETURN = 4
COL_MEDIAN_RETURN = 5
COL_BEST_RETURN = 6
COL_WORST_RETURN = 7

COLUMN_HEADERS = [
    "Pattern", "Direzione", "Occorrenze", "% Successo (IC 95%)",
    "Rend. medio", "Rend. mediano", "Migliore", "Peggiore",
]

DIRECTION_LABELS = {
    "bullish": "Rialzista",
    "bearish": "Ribassista",
    "neutral": "Neutro",
}

# Opzioni del filtro volume: (etichetta, min_relative_volume, max_relative_volume, descrizione_salvata)
VOLUME_FILTER_OPTIONS = [
    ("Tutte le occorrenze", None, None, "nessuno"),
    ("Solo volume alto (≥1.5x media)", 1.5, None, "volume>=1.5x"),
    ("Solo volume basso (≤0.7x media)", None, 0.7, "volume<=0.7x"),
]


class AnalysisPage(BasePage):

    def __init__(self, parent=None):
        super().__init__(
            title="Analisi",
            subtitle="Esperimenti di validazione statistica sui dati storici, prima di costruire strategie operative.",
            parent=parent,
        )

        self._last_results = []
        self._last_symbol = None
        self._last_timeframe = None
        self._last_horizon = None
        self._last_volume_filter_description = "nessuno"

        self._build_content()
        self._populate_dataset_selector()

    # ------------------------------------------------------------------
    def _build_content(self):
        container = QFrame()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)

        section_title = QLabel("Pattern di candele: validazione statistica")
        section_title.setStyleSheet(f"""
            color: {COLORS['text_primary']};
            font-size: 14px;
            font-weight: 600;
        """)
        layout.addWidget(section_title)

        explanation = QLabel(
            "Misura quante volte ogni pattern classico è apparso nei dati storici "
            "scaricati, e come si è comportato il prezzo nelle candele successive. "
            "Questo NON è un backtest di una strategia (nessun costo di transazione, "
            "nessuna gestione del rischio): è un test esplorativo per capire se un "
            "pattern ha un minimo di segnale statistico. L'intervallo di confidenza "
            "(IC 95%) indica il range plausibile della vera percentuale di successo: "
            "se include 50%, il pattern potrebbe non essere distinguibile dal puro caso."
        )
        explanation.setWordWrap(True)
        explanation.setStyleSheet(f"color: {COLORS['text_secondary']}; font-size: 12px;")
        layout.addWidget(explanation)

        layout.addLayout(self._build_controls_row())
        layout.addLayout(self._build_volume_row())

        self._status_label = QLabel("")
        self._status_label.setWordWrap(True)
        self._status_label.setStyleSheet(f"color: {COLORS['text_secondary']}; font-size: 12px;")
        layout.addWidget(self._status_label)

        self._table = self._build_table()
        layout.addWidget(self._table, stretch=1)

        self.add_content_widget(container)

    def _build_controls_row(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(12)

        row.addWidget(QLabel("Dataset:"))
        self._dataset_combo = QComboBox()
        self._dataset_combo.setMinimumWidth(180)
        self._style_combo(self._dataset_combo)
        row.addWidget(self._dataset_combo)

        row.addWidget(QLabel("Orizzonte (candele):"))
        self._horizon_spin = QSpinBox()
        self._horizon_spin.setRange(1, 200)
        self._horizon_spin.setValue(5)
        self._horizon_spin.setStyleSheet(f"""
            QSpinBox {{
                background-color: {COLORS['bg_elevated']};
                border: 1px solid {COLORS['border']};
                border-radius: 6px;
                padding: 4px 8px;
                color: {COLORS['text_primary']};
                font-size: 12.5px;
            }}
        """)
        row.addWidget(self._horizon_spin)

        run_btn = QPushButton("Esegui analisi")
        run_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        run_btn.setStyleSheet(self._primary_button_stylesheet())
        run_btn.clicked.connect(self._on_run_clicked)
        row.addWidget(run_btn)

        row.addStretch(1)
        return row

    def _build_volume_row(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(12)

        row.addWidget(QLabel("Filtro volume:"))
        self._volume_filter_combo = QComboBox()
        self._volume_filter_combo.setMinimumWidth(220)
        self._style_combo(self._volume_filter_combo)
        for label, min_vol, max_vol, description in VOLUME_FILTER_OPTIONS:
            self._volume_filter_combo.addItem(label, (min_vol, max_vol, description))
        row.addWidget(self._volume_filter_combo)

        volume_note = QLabel(
            "Volume relativo = rapporto rispetto alla media mobile a 20 candele "
            "(comparabile tra asset diversi, a differenza di una soglia assoluta)."
        )
        volume_note.setStyleSheet(f"color: {COLORS['text_disabled']}; font-size: 11px;")
        row.addWidget(volume_note)

        row.addStretch(1)

        self._save_btn = QPushButton("Salva risultati nel database")
        self._save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._save_btn.setStyleSheet(self._secondary_button_stylesheet())
        self._save_btn.clicked.connect(self._on_save_clicked)
        self._save_btn.setEnabled(False)
        row.addWidget(self._save_btn)

        return row

    def _style_combo(self, combo: QComboBox):
        combo.setStyleSheet(f"""
            QComboBox {{
                background-color: {COLORS['bg_elevated']};
                border: 1px solid {COLORS['border']};
                border-radius: 6px;
                padding: 4px 8px;
                color: {COLORS['text_primary']};
                font-size: 12.5px;
            }}
        """)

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
        table.setMinimumHeight(header_height + row_height * 13 + 4)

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
    def _populate_dataset_selector(self):
        datasets = list_dataset_info()
        self._dataset_combo.clear()

        if not datasets:
            self._status_label.setText(
                "Nessun dataset disponibile. Scarica prima dei dati dalla pagina 'Dati Storici'."
            )
            return

        for dataset in datasets:
            label = f"{dataset.symbol} — {dataset.timeframe} ({dataset.candle_count:,} candele)"
            self._dataset_combo.addItem(label, (dataset.symbol, dataset.timeframe))

        self._status_label.setText(
            f"{len(datasets)} dataset disponibili. Seleziona e premi 'Esegui analisi'."
        )

    # ------------------------------------------------------------------
    def _on_run_clicked(self):
        if self._dataset_combo.count() == 0:
            return

        symbol, timeframe = self._dataset_combo.currentData()
        horizon = self._horizon_spin.value()
        min_vol, max_vol, volume_filter_description = self._volume_filter_combo.currentData()

        df = load_candles_df(symbol, timeframe)
        if df is None or df.empty:
            self._status_label.setText(f"Impossibile caricare i dati per {symbol} {timeframe}.")
            self._table.setRowCount(0)
            self._save_btn.setEnabled(False)
            return

        short_dataset_warning = ""
        if len(df) < horizon + 10:
            short_dataset_warning = (
                f" Attenzione: dataset corto ({len(df)} candele) per un orizzonte di "
                f"{horizon} candele — i risultati potrebbero essere poco significativi."
            )

        results = evaluate_all_patterns(
            df, horizon=horizon,
            min_relative_volume=min_vol,
            max_relative_volume=max_vol,
        )

        if not results:
            self._status_label.setText(
                f"Nessun pattern trovato in {symbol} {timeframe} con questi filtri."
            )
            self._table.setRowCount(0)
            self._save_btn.setEnabled(False)
            return

        # Ordiniamo per numero di occorrenze decrescente: i pattern più
        # frequenti, e quindi le cui statistiche sono più affidabili
        # (basate su più campioni), in alto.
        results.sort(key=lambda r: r.occurrences, reverse=True)

        self._last_results = results
        self._last_symbol = symbol
        self._last_timeframe = timeframe
        self._last_horizon = horizon
        self._last_volume_filter_description = volume_filter_description

        self._populate_table(results)
        self._save_btn.setEnabled(True)

        self._status_label.setText(
            f"Analisi completata su {symbol} {timeframe}: {len(df):,} candele, "
            f"orizzonte {horizon} candele, filtro volume: "
            f"{self._volume_filter_combo.currentText()}.{short_dataset_warning} "
            f"Guarda sempre l'intervallo di confidenza: se include 50%, il segnale "
            f"potrebbe non essere distinguibile dal caso."
        )

    def _populate_table(self, results):
        self._table.setRowCount(len(results))

        for row, result in enumerate(results):
            if result.success_rate is not None:
                success_text = (
                    f"{result.success_rate * 100:.1f}% "
                    f"[{result.success_rate_ci_lower * 100:.1f}–{result.success_rate_ci_upper * 100:.1f}]"
                )
            else:
                success_text = "—"

            values = [
                result.pattern_label,
                DIRECTION_LABELS.get(result.direction, result.direction),
                f"{result.occurrences:,}",
                success_text,
                f"{result.average_return_pct:+.2f}%",
                f"{result.median_return_pct:+.2f}%",
                f"{result.best_return_pct:+.2f}%",
                f"{result.worst_return_pct:+.2f}%",
            ]

            for col, text in enumerate(values):
                item = QTableWidgetItem(text)
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if col in (COL_AVG_RETURN, COL_MEDIAN_RETURN) and text != "—":
                    item.setForeground(self._color_for_value_text(text))
                if col == COL_SUCCESS_RATE and result.success_rate is not None:
                    # Evidenziamo in modo neutro (non verde/rosso) se
                    # l'intervallo di confidenza include 50%: non è un
                    # "buon" o "cattivo" risultato in senso assoluto, è
                    # un'informazione sulla AFFIDABILITÀ del risultato,
                    # quindi usiamo il colore di avviso invece che
                    # successo/fallimento.
                    if result.success_rate_ci_lower <= 0.5 <= result.success_rate_ci_upper:
                        item.setForeground(self._to_qcolor(COLORS["warning"]))
                self._table.setItem(row, col, item)

    def _color_for_value_text(self, text: str):
        is_negative = text.startswith("-")
        return self._to_qcolor(COLORS["danger"] if is_negative else COLORS["success"])

    @staticmethod
    def _to_qcolor(color_hex: str):
        from PySide6.QtGui import QColor
        return QColor(color_hex)

    # ------------------------------------------------------------------
    def _on_save_clicked(self):
        if not self._last_results or self._last_symbol is None:
            return

        save_results(
            self._last_symbol,
            self._last_timeframe,
            self._last_results,
            horizon=self._last_horizon,
            volume_filter_description=self._last_volume_filter_description,
        )

        self._status_label.setText(
            f"{len(self._last_results)} risultati salvati nel database per "
            f"{self._last_symbol} {self._last_timeframe} (orizzonte {self._last_horizon}, "
            f"filtro: {self._last_volume_filter_description})."
        )

    # ------------------------------------------------------------------
    def showEvent(self, event):
        super().showEvent(event)
        # Se l'utente ha scaricato nuovi dataset dalla pagina "Dati
        # Storici" e torna su questa pagina, aggiorniamo la lista
        # disponibile senza richiedere un riavvio dell'app.
        self._populate_dataset_selector()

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
                font-size: 12.5px;
            }}
            QPushButton:hover {{
                background-color: {COLORS['accent_hover']};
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
