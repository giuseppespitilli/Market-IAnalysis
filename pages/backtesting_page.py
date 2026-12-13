"""
backtesting_page.py
---------------------
Pagina per eseguire il backtest di una strategia salvata su un dataset
storico e visualizzare i risultati: metriche aggregate, lista trade,
curva del capitale.
"""

import pyqtgraph as pg
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QHBoxLayout, QVBoxLayout, QLabel, QPushButton, QFrame,
    QComboBox, QDoubleSpinBox, QTableWidget, QTableWidgetItem,
    QHeaderView, QAbstractItemView, QProgressBar,
)
from styles.theme import COLORS
from ui.pages.base_page import BasePage
from core.strategy_store import list_strategies, load_strategy
from core.market_data_store import list_dataset_info
from core.backtest_worker import BacktestController, BacktestRequest


class BacktestingPage(BasePage):

    def __init__(self, parent=None):
        super().__init__(
            title="Backtesting",
            subtitle="Simula una strategia su dati storici e valuta le performance con costi di transazione reali.",
            parent=parent,
        )
        self._controller = None
        self._build_content()
        self._refresh_selectors()

    def _build_content(self):
        container = QFrame()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)

        # --- Configurazione ---
        cfg_frame = QFrame()
        cfg_frame.setStyleSheet(f"QFrame{{background:{COLORS['bg_elevated']};border:1px solid {COLORS['border']};border-radius:8px;}}")
        cfg_layout = QVBoxLayout(cfg_frame)
        cfg_layout.setContentsMargins(16, 12, 16, 12)
        cfg_layout.setSpacing(10)

        cfg_title = QLabel("Configurazione backtest")
        cfg_title.setStyleSheet(f"color:{COLORS['text_primary']};font-size:13px;font-weight:600;")
        cfg_layout.addWidget(cfg_title)

        row1 = QHBoxLayout()
        row1.setSpacing(12)
        row1.addWidget(QLabel("Strategia:"))
        self._strat_combo = QComboBox()
        self._strat_combo.setMinimumWidth(220)
        self._strat_combo.setStyleSheet(self._combo_style())
        row1.addWidget(self._strat_combo)
        row1.addSpacing(16)
        row1.addWidget(QLabel("Dataset:"))
        self._dataset_combo = QComboBox()
        self._dataset_combo.setMinimumWidth(220)
        self._dataset_combo.setStyleSheet(self._combo_style())
        row1.addWidget(self._dataset_combo)
        row1.addStretch(1)
        cfg_layout.addLayout(row1)

        row2 = QHBoxLayout()
        row2.setSpacing(12)
        row2.addWidget(QLabel("Capitale iniziale (USDT):"))
        self._capital_spin = QDoubleSpinBox()
        self._capital_spin.setRange(100, 1_000_000)
        self._capital_spin.setSingleStep(1000)
        self._capital_spin.setValue(10000)
        self._capital_spin.setDecimals(0)
        self._capital_spin.setStyleSheet(self._spin_style())
        row2.addWidget(self._capital_spin)
        row2.addSpacing(16)
        row2.addWidget(QLabel("Commissione per lato (%):"))
        self._commission_spin = QDoubleSpinBox()
        self._commission_spin.setRange(0.0, 2.0)
        self._commission_spin.setSingleStep(0.01)
        self._commission_spin.setValue(0.1)
        self._commission_spin.setDecimals(2)
        self._commission_spin.setStyleSheet(self._spin_style())
        self._commission_spin.setToolTip("Default 0.10% per lato (0.20% round trip). Binance spot maker/taker standard.")
        row2.addWidget(self._commission_spin)
        row2.addStretch(1)
        self._run_btn = QPushButton("Avvia backtest")
        self._run_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._run_btn.setStyleSheet(self._primary_btn_style())
        self._run_btn.clicked.connect(self._on_run)
        row2.addWidget(self._run_btn)
        cfg_layout.addLayout(row2)
        layout.addWidget(cfg_frame)

        self._status_label = QLabel("")
        self._status_label.setWordWrap(True)
        self._status_label.setStyleSheet(f"color:{COLORS['text_secondary']};font-size:12px;")
        layout.addWidget(self._status_label)

        self._progress = QProgressBar()
        self._progress.setVisible(False)
        self._progress.setRange(0, 0)
        self._progress.setStyleSheet(f"QProgressBar{{background:{COLORS['bg_elevated']};border:1px solid {COLORS['border']};border-radius:6px;height:18px;}}QProgressBar::chunk{{background:{COLORS['accent']};border-radius:6px;}}")
        layout.addWidget(self._progress)

        # --- Metriche risultati ---
        self._results_frame = QFrame()
        self._results_frame.setVisible(False)
        self._results_frame.setStyleSheet(f"QFrame{{background:{COLORS['bg_elevated']};border:1px solid {COLORS['border']};border-radius:8px;}}")
        res_layout = QVBoxLayout(self._results_frame)
        res_layout.setContentsMargins(16, 12, 16, 12)
        res_layout.setSpacing(12)

        res_title = QLabel("Risultati")
        res_title.setStyleSheet(f"color:{COLORS['text_primary']};font-size:13px;font-weight:600;")
        res_layout.addWidget(res_title)

        metrics_row = QHBoxLayout()
        metrics_row.setSpacing(0)
        self._metric_labels = {}
        metrics = [
            ("total_return", "Rendimento totale"),
            ("max_dd", "Max drawdown"),
            ("sharpe", "Sharpe ratio"),
            ("n_trades", "Trade totali"),
            ("win_rate", "Win rate"),
            ("profit_factor", "Profit factor"),
        ]
        for key, caption in metrics:
            block = QFrame()
            block.setFixedWidth(150)
            bl = QVBoxLayout(block)
            bl.setContentsMargins(8, 4, 8, 4)
            bl.setSpacing(2)
            val_lbl = QLabel("—")
            val_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            val_lbl.setStyleSheet(f"color:{COLORS['text_primary']};font-size:20px;font-weight:700;")
            cap_lbl = QLabel(caption)
            cap_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            cap_lbl.setStyleSheet(f"color:{COLORS['text_disabled']};font-size:10.5px;")
            bl.addWidget(val_lbl)
            bl.addWidget(cap_lbl)
            self._metric_labels[key] = val_lbl
            if metrics_row.count() > 0:
                sep = QFrame()
                sep.setFrameShape(QFrame.Shape.VLine)
                sep.setFixedWidth(1)
                sep.setStyleSheet(f"background:{COLORS['border']};")
                metrics_row.addWidget(sep)
            metrics_row.addWidget(block)
        metrics_row.addStretch(1)
        res_layout.addLayout(metrics_row)

        # Curva del capitale
        self._equity_plot = pg.PlotWidget()
        self._equity_plot.setMinimumHeight(180)
        self._equity_plot.showGrid(x=True, y=True, alpha=0.15)
        self._equity_plot.getAxis("left").setLabel("USDT")
        self._equity_plot.setStyleSheet(f"background:{COLORS['bg_primary']};")
        res_layout.addWidget(self._equity_plot)

        # Lista trade
        trade_lbl = QLabel("Lista trade")
        trade_lbl.setStyleSheet(f"color:{COLORS['text_secondary']};font-size:12px;font-weight:600;")
        res_layout.addWidget(trade_lbl)

        self._trade_table = QTableWidget(0, 6)
        self._trade_table.setHorizontalHeaderLabels(["#","Ingresso","Uscita","PnL lordo","PnL netto","Motivo"])
        self._trade_table.verticalHeader().setVisible(False)
        self._trade_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._trade_table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self._trade_table.setShowGrid(False)
        for c in range(6):
            self._trade_table.horizontalHeader().setSectionResizeMode(c, QHeaderView.ResizeMode.Stretch)
        self._trade_table.setMinimumHeight(200)
        self._trade_table.setMaximumHeight(350)
        self._trade_table.setStyleSheet(self._table_style())
        res_layout.addWidget(self._trade_table)

        layout.addWidget(self._results_frame)
        self.add_content_widget(container)

    def _refresh_selectors(self):
        self._strat_combo.clear()
        for m in list_strategies():
            self._strat_combo.addItem(m.name, m.strategy_id)

        self._dataset_combo.clear()
        for d in list_dataset_info():
            label = f"{d.symbol} — {d.timeframe} ({d.candle_count:,} candele)"
            self._dataset_combo.addItem(label, (d.symbol, d.timeframe))

        no_data = self._dataset_combo.count() == 0
        no_strat = self._strat_combo.count() == 0
        if no_data:
            self._status_label.setText("Nessun dataset disponibile. Scaricalo dalla pagina 'Dati Storici'.")
        elif no_strat:
            self._status_label.setText("Nessuna strategia salvata. Configurane una nella pagina 'Strategie'.")
        else:
            self._status_label.setText("Seleziona strategia e dataset, poi premi 'Avvia backtest'.")

    def _on_run(self):
        if self._strat_combo.count() == 0 or self._dataset_combo.count() == 0:
            return

        sid = self._strat_combo.currentData()
        strat = load_strategy(sid)
        if strat is None:
            self._status_label.setText("Impossibile caricare la strategia selezionata.")
            return

        symbol, timeframe = self._dataset_combo.currentData()

        req = BacktestRequest(
            symbol=symbol,
            timeframe=timeframe,
            strategy=strat,
            initial_capital=self._capital_spin.value(),
            commission_pct_per_side=self._commission_spin.value(),
        )

        self._run_btn.setEnabled(False)
        self._run_btn.setText("Backtest in corso...")
        self._progress.setVisible(True)
        self._results_frame.setVisible(False)
        self._status_label.setText(f"Esecuzione backtest su {symbol} {timeframe}...")

        self._controller = BacktestController(req, parent=self)
        self._controller.finished.connect(self._on_finished)
        self._controller.start()

    def _on_finished(self, outcome):
        self._run_btn.setEnabled(True)
        self._run_btn.setText("Avvia backtest")
        self._progress.setVisible(False)

        if not outcome.success:
            self._status_label.setText(f"Errore: {outcome.message}")
            return

        r = outcome.result
        self._status_label.setText(
            f"{outcome.message}  |  Commissione applicata: {r.commission_pct_per_side}% per lato."
        )

        # Metriche
        delta_color = COLORS["success"] if r.total_return_pct >= 0 else COLORS["danger"]
        self._metric_labels["total_return"].setText(f"{r.total_return_pct:+.2f}%")
        self._metric_labels["total_return"].setStyleSheet(f"color:{delta_color};font-size:20px;font-weight:700;")
        self._metric_labels["max_dd"].setText(f"{r.max_drawdown_pct:.2f}%")
        self._metric_labels["max_dd"].setStyleSheet(f"color:{COLORS['danger']};font-size:20px;font-weight:700;")
        self._metric_labels["sharpe"].setText(f"{r.sharpe_ratio:.3f}")
        self._metric_labels["sharpe"].setStyleSheet(f"color:{COLORS['text_primary']};font-size:20px;font-weight:700;")
        self._metric_labels["n_trades"].setText(str(r.n_trades))
        self._metric_labels["n_trades"].setStyleSheet(f"color:{COLORS['text_primary']};font-size:20px;font-weight:700;")
        self._metric_labels["win_rate"].setText(f"{r.win_rate:.1%}")
        wr_color = COLORS["success"] if r.win_rate >= 0.5 else COLORS["danger"]
        self._metric_labels["win_rate"].setStyleSheet(f"color:{wr_color};font-size:20px;font-weight:700;")
        pf_text = f"{r.profit_factor:.2f}" if r.profit_factor != float("inf") else "∞"
        pf_color = COLORS["success"] if r.profit_factor >= 1.0 else COLORS["danger"]
        self._metric_labels["profit_factor"].setText(pf_text)
        self._metric_labels["profit_factor"].setStyleSheet(f"color:{pf_color};font-size:20px;font-weight:700;")

        # Curva del capitale
        self._equity_plot.clear()
        if len(r.capital_curve) > 1:
            x = list(range(len(r.capital_curve)))
            curve_color = COLORS["success"] if r.total_return_pct >= 0 else COLORS["danger"]
            self._equity_plot.plot(x, r.capital_curve, pen=pg.mkPen(QColor(curve_color), width=2))
            # Linea del capitale iniziale
            self._equity_plot.addLine(y=r.initial_capital,
                pen=pg.mkPen(QColor(COLORS["text_disabled"]), width=1, style=Qt.PenStyle.DashLine))

        # Lista trade
        self._trade_table.setRowCount(len(r.trades))
        for i, t in enumerate(r.trades):
            pnl_color = COLORS["success"] if t.pnl_net_pct > 0 else COLORS["danger"]
            reason_labels = {"stop_loss":"Stop Loss","take_profit":"Take Profit","max_candles":"Scadenza"}
            values = [
                str(i+1),
                f"{t.entry_price:.4f}",
                f"{t.exit_price:.4f}",
                f"{t.pnl_gross_pct:+.2f}%",
                f"{t.pnl_net_pct:+.2f}%",
                reason_labels.get(t.exit_reason, t.exit_reason),
            ]
            for col, text in enumerate(values):
                item = QTableWidgetItem(text)
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if col in (3, 4):
                    item.setForeground(QColor(pnl_color))
                self._trade_table.setItem(i, col, item)

        self._results_frame.setVisible(True)

    def showEvent(self, event):
        super().showEvent(event)
        self._refresh_selectors()

    def _combo_style(self): return f"QComboBox{{background:{COLORS['bg_elevated']};border:1px solid {COLORS['border']};border-radius:6px;padding:4px 8px;color:{COLORS['text_primary']};font-size:12px;}}"
    def _spin_style(self): return f"QSpinBox,QDoubleSpinBox{{background:{COLORS['bg_elevated']};border:1px solid {COLORS['border']};border-radius:6px;padding:4px 8px;color:{COLORS['text_primary']};font-size:12px;}}"
    def _table_style(self): return f"QTableWidget{{background:{COLORS['bg_elevated']};border:1px solid {COLORS['border']};border-radius:8px;}}QHeaderView::section{{background:{COLORS['bg_secondary']};color:{COLORS['text_secondary']};border:none;padding:6px;font-size:11px;}}QTableWidget::item{{padding:4px;color:{COLORS['text_primary']};font-size:12px;}}"
    def _primary_btn_style(self): return f"QPushButton{{background:{COLORS['accent']};color:white;border:none;border-radius:6px;padding:7px 20px;font-weight:600;font-size:12.5px;}}QPushButton:hover{{background:{COLORS['accent_hover']};}}QPushButton:disabled{{background:{COLORS['bg_hover']};color:{COLORS['text_disabled']};}}"
