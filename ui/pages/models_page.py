"""
models_page.py
------------------
Pagina per allenare, valutare e gestire modelli di classificazione
(LightGBM) per la previsione della direzione futura del prezzo.

Layout:
  - Sezione configurazione: dataset, parametri di feature/label,
    parametri del modello (num_leaves, learning_rate, ecc.)
  - Sezione risultati: accuracy vs baseline, matrice di confusione
    (testo), top feature per importanza
  - Sezione modelli salvati: tabella con tutti i modelli allenati,
    con possibilità di eliminazione

Tutto il training gira in background (ModelTrainingController): la
UI non si blocca mai, anche per dataset grandi.
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout, QVBoxLayout, QLabel, QPushButton, QFrame, QComboBox,
    QTableWidget, QTableWidgetItem, QHeaderView, QAbstractItemView,
    QSpinBox, QDoubleSpinBox, QMessageBox,
)
from PySide6.QtGui import QColor

from styles.theme import COLORS
from ui.pages.base_page import BasePage

from core.market_data_store import list_dataset_info
from core.model_store import list_models, delete_model
from core.model_training_worker import ModelTrainingController, TrainingRequest
from core.model_prediction_worker import ModelPredictionController
from core.feature_engineering import LABEL_NAMES
from ui.widgets.prediction_chart_widget import PredictionChartWidget


# Feature di default: tutte scale-invariant, copre prezzo/indicatori/volume/tempo
DEFAULT_FEATURE_COLUMNS = [
    "return_1", "return_3", "return_5", "return_10", "return_20",
    "body_ratio", "upper_shadow_ratio", "lower_shadow_ratio", "close_position_in_range",
    "close_to_sma_pct", "close_to_ema_pct", "rsi", "macd_histogram_norm",
    "bollinger_position", "bollinger_width_pct",
    "relative_volume", "volume_trend_pct",
    "hour_sin", "hour_cos", "day_of_week",
]

# Colonne tabella modelli salvati
COL_MODEL_ID = 0
COL_SYMBOL = 1
COL_TIMEFRAME = 2
COL_MODEL_TYPE = 3
COL_HORIZON = 4
COL_ACCURACY = 5
COL_BASELINE = 6
COL_DELTA = 7
COL_SAMPLES = 8
COL_DATE = 9
COL_DELETE = 10

SAVED_MODELS_HEADERS = [
    "ID", "Asset", "TF", "Tipo modello", "Orizz.", "Accuracy", "Baseline", "Delta", "Campioni", "Data", ""
]


class ModelsPage(BasePage):

    def __init__(self, parent=None):
        super().__init__(
            title="Modelli",
            subtitle="Allena e valuta modelli di classificazione per prevedere la direzione del prezzo.",
            parent=parent,
        )
        self._controller = None
        self._prediction_controller = None
        self._saved_models_list = []  # cache per accesso ai metadati dalla tabella
        self._build_content()
        self._refresh_datasets()
        self._refresh_saved_models()

    # ------------------------------------------------------------------
    def _build_content(self):
        container = QFrame()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(16)

        layout.addLayout(self._build_config_section())

        self._status_label = QLabel("")
        self._status_label.setWordWrap(True)
        self._status_label.setStyleSheet(f"color: {COLORS['text_secondary']}; font-size: 12px;")
        layout.addWidget(self._status_label)

        self._results_frame = self._build_results_section()
        self._results_frame.setVisible(False)
        layout.addWidget(self._results_frame)

        layout.addWidget(self._build_separator())
        layout.addLayout(self._build_saved_models_section())

        layout.addWidget(self._build_separator())
        layout.addLayout(self._build_prediction_section())

        self.add_content_widget(container)

    # ------------------------------------------------------------------
    # Sezione configurazione
    # ------------------------------------------------------------------
    def _build_config_section(self) -> QVBoxLayout:
        layout = QVBoxLayout()
        layout.setSpacing(10)

        title = QLabel("Configurazione training")
        title.setStyleSheet(f"color: {COLORS['text_primary']}; font-size: 14px; font-weight: 600;")
        layout.addWidget(title)

        # Riga 1: dataset + tipo modello + pulsante avvia
        row1 = QHBoxLayout()
        row1.setSpacing(12)

        row1.addWidget(QLabel("Dataset:"))
        self._dataset_combo = QComboBox()
        self._dataset_combo.setMinimumWidth(200)
        self._style_combo(self._dataset_combo)
        row1.addWidget(self._dataset_combo)

        row1.addWidget(QLabel("Tipo modello:"))
        self._model_type_combo = QComboBox()
        self._model_type_combo.addItem("LightGBM Classifier")
        self._model_type_combo.setMinimumWidth(160)
        self._style_combo(self._model_type_combo)
        row1.addWidget(self._model_type_combo)

        row1.addStretch(1)

        self._train_btn = QPushButton("Avvia training")
        self._train_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._train_btn.setStyleSheet(self._primary_button_stylesheet())
        self._train_btn.clicked.connect(self._on_train_clicked)
        row1.addWidget(self._train_btn)
        layout.addLayout(row1)

        # Riga 2: parametri label
        row2 = QHBoxLayout()
        row2.setSpacing(12)
        row2.addWidget(QLabel("Orizzonte (candele):"))
        self._horizon_spin = QSpinBox()
        self._horizon_spin.setRange(1, 100)
        self._horizon_spin.setValue(5)
        self._style_spin(self._horizon_spin)
        row2.addWidget(self._horizon_spin)

        row2.addWidget(QLabel("Soglia % (±):"))
        self._threshold_spin = QDoubleSpinBox()
        self._threshold_spin.setRange(0.1, 10.0)
        self._threshold_spin.setSingleStep(0.1)
        self._threshold_spin.setValue(0.5)
        self._threshold_spin.setDecimals(1)
        self._style_spin(self._threshold_spin)
        row2.addWidget(self._threshold_spin)
        row2.addStretch(1)
        layout.addLayout(row2)

        # Riga 3: parametri modello
        row3 = QHBoxLayout()
        row3.setSpacing(12)

        row3.addWidget(QLabel("Num. foglie:"))
        self._num_leaves_spin = QSpinBox()
        self._num_leaves_spin.setRange(4, 256)
        self._num_leaves_spin.setValue(31)
        self._style_spin(self._num_leaves_spin)
        row3.addWidget(self._num_leaves_spin)

        row3.addWidget(QLabel("Alberi:"))
        self._n_estimators_spin = QSpinBox()
        self._n_estimators_spin.setRange(10, 2000)
        self._n_estimators_spin.setSingleStep(50)
        self._n_estimators_spin.setValue(200)
        self._style_spin(self._n_estimators_spin)
        row3.addWidget(self._n_estimators_spin)

        row3.addWidget(QLabel("Learning rate:"))
        self._lr_spin = QDoubleSpinBox()
        self._lr_spin.setRange(0.001, 0.5)
        self._lr_spin.setSingleStep(0.01)
        self._lr_spin.setValue(0.05)
        self._lr_spin.setDecimals(3)
        self._style_spin(self._lr_spin)
        row3.addWidget(self._lr_spin)
        row3.addStretch(1)
        layout.addLayout(row3)

        return layout

    # ------------------------------------------------------------------
    # Sezione risultati
    # ------------------------------------------------------------------
    def _build_results_section(self) -> QFrame:
        frame = QFrame()
        frame.setStyleSheet(f"""
            QFrame {{
                background-color: {COLORS['bg_elevated']};
                border: 1px solid {COLORS['border']};
                border-radius: 8px;
            }}
        """)
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(14)

        # Titolo + tipo modello
        header_row = QHBoxLayout()
        title = QLabel("Risultati ultimo training")
        title.setStyleSheet(f"color: {COLORS['text_primary']}; font-size: 13px; font-weight: 600;")
        header_row.addWidget(title)
        header_row.addStretch(1)
        self._result_model_type_label = QLabel("")
        self._result_model_type_label.setStyleSheet(f"color: {COLORS['text_disabled']}; font-size: 11px;")
        header_row.addWidget(self._result_model_type_label)
        layout.addLayout(header_row)

        # --- Accuracy / Baseline / Delta con larghezze fisse ---
        acc_frame = QFrame()
        acc_frame.setStyleSheet(f"""
            QFrame {{
                background-color: {COLORS['bg_primary']};
                border: 1px solid {COLORS['border']};
                border-radius: 6px;
            }}
        """)
        acc_layout = QHBoxLayout(acc_frame)
        acc_layout.setContentsMargins(12, 10, 12, 10)
        acc_layout.setSpacing(0)

        def metric_block(label_text):
            block = QFrame()
            block.setFixedWidth(180)
            bl = QVBoxLayout(block)
            bl.setContentsMargins(8, 4, 8, 4)
            bl.setSpacing(2)
            value_lbl = QLabel("—")
            value_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            caption_lbl = QLabel(label_text)
            caption_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            caption_lbl.setStyleSheet(f"color: {COLORS['text_disabled']}; font-size: 10.5px;")
            bl.addWidget(value_lbl)
            bl.addWidget(caption_lbl)
            return block, value_lbl

        acc_block, self._accuracy_label = metric_block("Accuracy (test set)")
        baseline_block, self._baseline_label = metric_block("Baseline (classe più freq.)")
        delta_block, self._delta_label = metric_block("Differenza")

        self._accuracy_label.setStyleSheet(f"color: {COLORS['text_primary']}; font-size: 24px; font-weight: 700;")
        self._baseline_label.setStyleSheet(f"color: {COLORS['text_secondary']}; font-size: 24px;")
        self._delta_label.setStyleSheet(f"color: {COLORS['text_primary']}; font-size: 20px; font-weight: 600;")

        acc_layout.addWidget(acc_block)
        acc_layout.addWidget(self._build_vertical_separator())
        acc_layout.addWidget(baseline_block)
        acc_layout.addWidget(self._build_vertical_separator())
        acc_layout.addWidget(delta_block)
        acc_layout.addStretch(1)
        layout.addWidget(acc_frame)

        # --- Riga inferiore: matrice di confusione a sinistra, importanza feature a destra ---
        bottom_row = QHBoxLayout()
        bottom_row.setSpacing(14)

        # Matrice di confusione come QTableWidget
        cm_col = QVBoxLayout()
        cm_col.setSpacing(4)
        cm_title = QLabel("Matrice di confusione (riga=reale, colonna=predetto)")
        cm_title.setStyleSheet(f"color: {COLORS['text_secondary']}; font-size: 11px; font-weight: 600;")
        cm_col.addWidget(cm_title)

        self._confusion_table = QTableWidget(0, 0)
        self._confusion_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._confusion_table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self._confusion_table.setShowGrid(True)
        self._confusion_table.verticalHeader().setDefaultSectionSize(28)
        self._confusion_table.horizontalHeader().setDefaultSectionSize(80)
        self._confusion_table.setFixedHeight(130)
        self._confusion_table.setStyleSheet(self._table_stylesheet())
        cm_col.addWidget(self._confusion_table)

        self._dist_label = QLabel("")
        self._dist_label.setStyleSheet(f"color: {COLORS['text_secondary']}; font-size: 11px;")
        cm_col.addWidget(self._dist_label)
        bottom_row.addLayout(cm_col, stretch=1)

        # Importanza feature come QTableWidget
        fi_col = QVBoxLayout()
        fi_col.setSpacing(4)
        fi_title = QLabel("Feature più importanti")
        fi_title.setStyleSheet(f"color: {COLORS['text_secondary']}; font-size: 11px; font-weight: 600;")
        fi_col.addWidget(fi_title)

        self._feature_table = QTableWidget(0, 2)
        self._feature_table.setHorizontalHeaderLabels(["Feature", "Importanza"])
        self._feature_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self._feature_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        self._feature_table.setColumnWidth(1, 80)
        self._feature_table.verticalHeader().setVisible(False)
        self._feature_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._feature_table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self._feature_table.setShowGrid(False)
        self._feature_table.verticalHeader().setDefaultSectionSize(24)
        self._feature_table.setFixedHeight(130)
        self._feature_table.setStyleSheet(self._table_stylesheet())
        fi_col.addWidget(self._feature_table)
        fi_col.addWidget(QLabel(""))  # spacer per allineare altezza con cm_col
        bottom_row.addLayout(fi_col, stretch=1)

        layout.addLayout(bottom_row)
        return frame

    # ------------------------------------------------------------------
    # Sezione modelli salvati
    # ------------------------------------------------------------------
    def _build_saved_models_section(self) -> QVBoxLayout:
        layout = QVBoxLayout()
        layout.setSpacing(8)

        header_row = QHBoxLayout()
        title = QLabel("Modelli salvati")
        title.setStyleSheet(f"color: {COLORS['text_primary']}; font-size: 14px; font-weight: 600;")
        header_row.addWidget(title)
        header_row.addStretch(1)
        layout.addLayout(header_row)

        self._saved_models_table = QTableWidget(0, len(SAVED_MODELS_HEADERS))
        self._saved_models_table.setHorizontalHeaderLabels(SAVED_MODELS_HEADERS)
        self._saved_models_table.verticalHeader().setVisible(False)
        self._saved_models_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._saved_models_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._saved_models_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._saved_models_table.setShowGrid(False)
        self._saved_models_table.itemSelectionChanged.connect(self._on_model_selection_changed)

        header = self._saved_models_table.horizontalHeader()
        for col in range(len(SAVED_MODELS_HEADERS) - 1):
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(COL_DELETE, QHeaderView.ResizeMode.Fixed)
        self._saved_models_table.setColumnWidth(COL_DELETE, 80)

        header_height = 32
        row_height = 28
        self._saved_models_table.verticalHeader().setDefaultSectionSize(row_height)
        self._saved_models_table.setMinimumHeight(header_height + row_height * 5 + 4)

        self._saved_models_table.setStyleSheet(f"""
            QTableWidget {{
                background-color: {COLORS['bg_elevated']};
                border: 1px solid {COLORS['border']};
                border-radius: 8px;
            }}
            QHeaderView::section {{
                background-color: {COLORS['bg_secondary']};
                color: {COLORS['text_secondary']};
                border: none;
                padding: 8px;
                font-size: 11px;
            }}
            QTableWidget::item {{
                padding: 4px;
                color: {COLORS['text_primary']};
                font-size: 11.5px;
            }}
        """)
        layout.addWidget(self._saved_models_table)
        return layout

    # ------------------------------------------------------------------
    # Popolamento
    # ------------------------------------------------------------------
    def _refresh_datasets(self):
        datasets = list_dataset_info()
        self._dataset_combo.clear()
        for d in datasets:
            label = f"{d.symbol} — {d.timeframe} ({d.candle_count:,} candele)"
            self._dataset_combo.addItem(label, (d.symbol, d.timeframe))
        if not datasets:
            self._status_label.setText(
                "Nessun dataset disponibile. Scarica prima dei dati dalla pagina 'Dati Storici'."
            )

    # ------------------------------------------------------------------
    # Sezione grafico previsioni
    # ------------------------------------------------------------------
    def _build_prediction_section(self) -> QVBoxLayout:
        layout = QVBoxLayout()
        layout.setSpacing(8)

        header_row = QHBoxLayout()
        title = QLabel("Visualizza previsioni su grafico")
        title.setStyleSheet(f"color: {COLORS['text_primary']}; font-size: 14px; font-weight: 600;")
        header_row.addWidget(title)
        header_row.addStretch(1)

        self._visualize_btn = QPushButton("Visualizza modello selezionato")
        self._visualize_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._visualize_btn.setStyleSheet(self._primary_button_stylesheet())
        self._visualize_btn.clicked.connect(self._on_visualize_clicked)
        self._visualize_btn.setEnabled(False)
        header_row.addWidget(self._visualize_btn)
        layout.addLayout(header_row)

        legend_label = QLabel(
            "▲ verde pieno = Su corretto   ▲ rosso vuoto = Su sbagliato   "
            "▼ verde pieno = Giù corretto   ▼ rosso vuoto = Giù sbagliato   "
            "● grigio = Laterale   |   I marker compaiono solo sul test set (20% più recente)."
        )
        legend_label.setWordWrap(True)
        legend_label.setStyleSheet(f"color: {COLORS['text_disabled']}; font-size: 11px;")
        layout.addWidget(legend_label)

        self._prediction_status_label = QLabel(
            "Seleziona una riga nella tabella dei modelli salvati e premi il pulsante."
        )
        self._prediction_status_label.setStyleSheet(f"color: {COLORS['text_secondary']}; font-size: 12px;")
        layout.addWidget(self._prediction_status_label)

        self._prediction_chart = PredictionChartWidget()
        self._prediction_chart.setMinimumHeight(380)
        self._prediction_chart.setVisible(False)
        layout.addWidget(self._prediction_chart)

        return layout

    def _on_visualize_clicked(self):
        row = self._saved_models_table.currentRow()
        if row < 0 or row >= len(self._saved_models_list):
            self._prediction_status_label.setText(
                "Seleziona prima una riga nella tabella dei modelli salvati."
            )
            return

        metadata = self._saved_models_list[row]

        self._visualize_btn.setEnabled(False)
        self._visualize_btn.setText("Calcolo previsioni...")
        self._prediction_status_label.setText(
            f"Carico dati e calcolo previsioni per {metadata.symbol} {metadata.timeframe}..."
        )
        self._prediction_chart.setVisible(False)

        self._prediction_controller = ModelPredictionController(metadata, parent=self)
        self._prediction_controller.finished.connect(self._on_prediction_finished)
        self._prediction_controller.start()

    def _on_prediction_finished(self, result):
        self._visualize_btn.setEnabled(True)
        self._visualize_btn.setText("Visualizza modello selezionato")

        if not result.success:
            self._prediction_status_label.setText(f"Errore: {result.message}")
            return

        self._prediction_chart.set_predictions(
            candles=result.candles,
            predictions=result.predictions,
            true_labels=result.true_labels,
            test_start_index=result.test_start_index,
        )
        self._prediction_chart.setVisible(True)

        n_test = len(result.predictions)
        n_correct = sum(p == t for p, t in zip(result.predictions, result.true_labels))
        self._prediction_status_label.setText(
            f"{result.message}  |  "
            f"Corrette: {n_correct}/{n_test} ({result.test_accuracy:.1%})  |  "
            f"Grafico completo; i marker partono dal test set (parte destra)."
        )

    def _refresh_saved_models(self):
        models = list_models()
        self._saved_models_list = models  # cache per accesso da _on_visualize_clicked
        self._saved_models_table.setRowCount(len(models))

        for row, m in enumerate(models):
            delta = m.accuracy - m.baseline_accuracy
            delta_text = f"{delta:+.1%}"
            date_text = m.created_at.strftime("%d/%m/%y %H:%M") if m.created_at else "—"

            values = [
                m.model_id[-15:],
                m.symbol,
                m.timeframe,
                m.model_type,
                str(m.horizon),
                f"{m.accuracy:.1%}",
                f"{m.baseline_accuracy:.1%}",
                delta_text,
                f"{m.train_samples + m.test_samples:,}",
                date_text,
            ]

            for col, text in enumerate(values):
                item = QTableWidgetItem(text)
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if col == COL_DELTA:
                    item.setForeground(QColor(COLORS["success"] if delta >= 0 else COLORS["danger"]))
                self._saved_models_table.setItem(row, col, item)

            delete_btn = QPushButton("Elimina")
            delete_btn.setStyleSheet(f"""
                QPushButton {{
                    background: transparent;
                    color: {COLORS['danger']};
                    border: 1px solid {COLORS['danger']};
                    border-radius: 4px;
                    font-size: 11px;
                    padding: 2px 6px;
                }}
                QPushButton:hover {{
                    background: {COLORS['danger']};
                    color: white;
                }}
            """)
            delete_btn.clicked.connect(lambda checked, mid=m.model_id: self._on_delete_model(mid))
            self._saved_models_table.setCellWidget(row, COL_DELETE, delete_btn)

    # ------------------------------------------------------------------
    # Azioni
    # ------------------------------------------------------------------
    def _on_train_clicked(self):
        if self._dataset_combo.count() == 0:
            return

        symbol, timeframe = self._dataset_combo.currentData()

        request = TrainingRequest(
            symbol=symbol,
            timeframe=timeframe,
            horizon=self._horizon_spin.value(),
            threshold_pct=self._threshold_spin.value(),
            train_fraction=0.8,
            feature_columns=DEFAULT_FEATURE_COLUMNS,
            num_leaves=self._num_leaves_spin.value(),
            max_depth=-1,
            learning_rate=self._lr_spin.value(),
            n_estimators=self._n_estimators_spin.value(),
            min_child_samples=20,
            model_type=self._model_type_combo.currentText(),
        )

        self._train_btn.setEnabled(False)
        self._train_btn.setText("Training in corso...")
        self._results_frame.setVisible(False)
        self._status_label.setText(
            f"Training su {symbol} {timeframe}, orizzonte {request.horizon} candele, "
            f"soglia ±{request.threshold_pct}%..."
        )

        self._controller = ModelTrainingController(request, parent=self)
        self._controller.finished.connect(self._on_training_finished)
        self._controller.start()

    def _on_training_finished(self, outcome):
        self._train_btn.setEnabled(True)
        self._train_btn.setText("Avvia training")

        if not outcome.success:
            self._status_label.setText(f"Training fallito: {outcome.message}")
            return

        result = outcome.training_result
        baseline = outcome.baseline_accuracy
        delta = result.accuracy - baseline

        # Tipo modello
        self._result_model_type_label.setText(self._model_type_combo.currentText())

        # Accuracy / baseline / delta
        self._accuracy_label.setText(f"{result.accuracy:.1%}")
        self._baseline_label.setText(f"{baseline:.1%}")

        delta_color = COLORS["success"] if delta >= 0 else COLORS["danger"]
        self._delta_label.setText(f"{delta:+.1%}")
        self._delta_label.setStyleSheet(f"color: {delta_color}; font-size: 20px; font-weight: 600;")

        # Matrice di confusione come QTableWidget
        labels = result.class_labels
        label_names = [LABEL_NAMES.get(int(l), str(l)) for l in labels]
        cm = result.confusion_matrix
        n = len(label_names)

        self._confusion_table.setRowCount(n)
        self._confusion_table.setColumnCount(n)
        self._confusion_table.setHorizontalHeaderLabels(label_names)
        self._confusion_table.setVerticalHeaderLabels(label_names)

        max_val = max(max(row) for row in cm) if cm else 1
        for i, row_vals in enumerate(cm):
            for j, val in enumerate(row_vals):
                item = QTableWidgetItem(str(val))
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                # Cella diagonale (predizione corretta): evidenzia in verde
                if i == j:
                    item.setForeground(QColor(COLORS["success"]))
                self._confusion_table.setItem(i, j, item)

        # Distribuzione test
        test_dist = result.test_class_distribution
        dist_parts = [f"{LABEL_NAMES.get(int(k), str(k))}: {v}" for k, v in sorted(test_dist.items())]
        self._dist_label.setText(f"Distribuzione: {', '.join(dist_parts)}")

        # Importanza feature come QTableWidget
        top_features = list(result.feature_importance.items())[:8]
        self._feature_table.setRowCount(len(top_features))
        for row_idx, (name, importance) in enumerate(top_features):
            name_item = QTableWidgetItem(name)
            name_item.setForeground(QColor(COLORS["text_primary"]))
            val_item = QTableWidgetItem(f"{importance:.3f}")
            val_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            val_item.setForeground(QColor(COLORS["accent"]))
            self._feature_table.setItem(row_idx, 0, name_item)
            self._feature_table.setItem(row_idx, 1, val_item)

        self._results_frame.setVisible(True)

        beat_baseline = "✓ supera la baseline" if delta > 0 else "✗ non supera la baseline"
        self._status_label.setText(
            f"Training completato — {beat_baseline} ({delta:+.1%}). "
            f"Train: {result.train_samples:,} campioni | Test: {result.test_samples:,} campioni. "
            f"Modello salvato: {outcome.model_id}"
        )

        self._refresh_saved_models()

    def _on_model_selection_changed(self):
        has_selection = self._saved_models_table.currentRow() >= 0
        self._visualize_btn.setEnabled(has_selection)

    def _on_delete_model(self, model_id: str):
        reply = QMessageBox.question(
            self, "Conferma eliminazione",
            f"Eliminare il modello {model_id[-20:]}?\nQuesta operazione non è reversibile.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            delete_model(model_id)
            self._refresh_saved_models()

    # ------------------------------------------------------------------
    def showEvent(self, event):
        super().showEvent(event)
        self._refresh_datasets()
        self._refresh_saved_models()

    # ------------------------------------------------------------------
    def _build_separator(self) -> QFrame:
        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setStyleSheet(f"color: {COLORS['border']};")
        return line

    def _build_vertical_separator(self) -> QFrame:
        line = QFrame()
        line.setFrameShape(QFrame.Shape.VLine)
        line.setFixedWidth(1)
        line.setStyleSheet(f"background-color: {COLORS['border']};")
        return line

    def _table_stylesheet(self) -> str:
        return f"""
            QTableWidget {{
                background-color: transparent;
                border: 1px solid {COLORS['border']};
                border-radius: 4px;
                gridline-color: {COLORS['border']};
            }}
            QHeaderView::section {{
                background-color: {COLORS['bg_secondary']};
                color: {COLORS['text_secondary']};
                border: none;
                padding: 4px;
                font-size: 11px;
            }}
            QTableWidget::item {{
                padding: 4px;
                color: {COLORS['text_primary']};
                font-size: 11.5px;
            }}
        """

    def _style_combo(self, combo):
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

    def _style_spin(self, spin):
        spin.setStyleSheet(f"""
            QSpinBox, QDoubleSpinBox {{
                background-color: {COLORS['bg_elevated']};
                border: 1px solid {COLORS['border']};
                border-radius: 6px;
                padding: 4px 8px;
                color: {COLORS['text_primary']};
                font-size: 12.5px;
            }}
        """)

    def _primary_button_stylesheet(self) -> str:
        return f"""
            QPushButton {{
                background-color: {COLORS['accent']};
                color: white;
                border: none;
                border-radius: 6px;
                padding: 7px 20px;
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
