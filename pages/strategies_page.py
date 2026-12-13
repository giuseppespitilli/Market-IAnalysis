"""
strategies_page.py
--------------------
Pagina per configurare, salvare e gestire strategie di trading.
Condizioni di ingresso: pattern (OR), contesto, indicatori, modello ML (AND).
Condizioni di uscita: stop loss, take profit, max candele.
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout, QVBoxLayout, QLabel, QPushButton, QFrame,
    QLineEdit, QComboBox, QCheckBox, QDoubleSpinBox, QSpinBox,
    QTableWidget, QTableWidgetItem, QHeaderView, QAbstractItemView,
    QMessageBox, QGroupBox,
)
from styles.theme import COLORS
from ui.pages.base_page import BasePage
from core.strategy_engine import default_strategy
from core.strategy_store import save_strategy, load_strategy, list_strategies, delete_strategy
from core.candle_patterns import PATTERN_REGISTRY
from core.model_store import list_models

PATTERN_OPTIONS = [(key, label) for key, label, _, _ in PATTERN_REGISTRY]
TREND_OPTIONS = [("any","Qualsiasi"),("up","Rialzista"),("down","Ribassista"),("flat","Laterale")]
VOLATILITY_OPTIONS = [("any","Qualsiasi"),("low","Bassa"),("normal","Normale"),("high","Alta")]


class StrategiesPage(BasePage):

    def __init__(self, parent=None):
        super().__init__(
            title="Strategie",
            subtitle="Configura regole di ingresso/uscita combinando pattern, contesto e modelli ML.",
            parent=parent,
        )
        self._current_strategy_id = None
        self._build_content()
        self._refresh_saved_strategies()

    def _build_content(self):
        container = QFrame()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)

        top_row = QHBoxLayout()
        top_row.addWidget(QLabel("Nome strategia:"))
        self._name_edit = QLineEdit("Nuova strategia")
        self._name_edit.setStyleSheet(self._input_style())
        top_row.addWidget(self._name_edit, stretch=1)
        top_row.addSpacing(12)
        save_btn = QPushButton("Salva strategia")
        save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_btn.setStyleSheet(self._primary_btn_style())
        save_btn.clicked.connect(self._on_save)
        top_row.addWidget(save_btn)
        new_btn = QPushButton("Nuova")
        new_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        new_btn.setStyleSheet(self._secondary_btn_style())
        new_btn.clicked.connect(self._on_new)
        top_row.addWidget(new_btn)
        layout.addLayout(top_row)

        self._status_label = QLabel("")
        self._status_label.setStyleSheet(f"color: {COLORS['text_secondary']}; font-size: 12px;")
        layout.addWidget(self._status_label)

        main_row = QHBoxLayout()
        main_row.setSpacing(16)
        main_row.addLayout(self._build_entry_section(), stretch=3)
        main_row.addLayout(self._build_exit_section(), stretch=2)
        layout.addLayout(main_row)

        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet(f"color: {COLORS['border']};")
        layout.addWidget(sep)
        layout.addLayout(self._build_saved_section())
        self.add_content_widget(container)

    def _build_entry_section(self):
        layout = QVBoxLayout()
        layout.setSpacing(10)
        lbl = QLabel("Condizioni di ingresso (tutte in AND; pattern in OR)")
        lbl.setStyleSheet(f"color: {COLORS['text_primary']}; font-size: 13px; font-weight: 600;")
        layout.addWidget(lbl)

        pat_box = QGroupBox("Pattern di candele")
        pat_box.setStyleSheet(self._groupbox_style())
        pat_layout = QVBoxLayout(pat_box)
        pat_layout.setSpacing(4)
        self._pattern_checks = {}
        row_h = None
        for i, (key, label) in enumerate(PATTERN_OPTIONS):
            if i % 3 == 0:
                row_h = QHBoxLayout()
                pat_layout.addLayout(row_h)
            cb = QCheckBox(label)
            cb.setStyleSheet(f"color: {COLORS['text_primary']}; font-size: 12px;")
            self._pattern_checks[key] = cb
            row_h.addWidget(cb)
        if row_h:
            row_h.addStretch(1)
        layout.addWidget(pat_box)

        ctx_box = QGroupBox("Contesto di mercato")
        ctx_box.setStyleSheet(self._groupbox_style())
        ctx_layout = QVBoxLayout(ctx_box)
        ctx_layout.setSpacing(6)
        ctx_layout.addLayout(self._labeled_combo("Trend:", TREND_OPTIONS, "_trend_combo"))
        ctx_layout.addLayout(self._labeled_combo("Volatilita':", VOLATILITY_OPTIONS, "_volatility_combo"))
        bool_row = QHBoxLayout()
        self._near_support_cb = QCheckBox("Vicino al supporto")
        self._near_support_cb.setStyleSheet(f"color: {COLORS['text_primary']}; font-size: 12px;")
        self._near_resistance_cb = QCheckBox("Vicino alla resistenza")
        self._near_resistance_cb.setStyleSheet(f"color: {COLORS['text_primary']}; font-size: 12px;")
        bool_row.addWidget(self._near_support_cb)
        bool_row.addWidget(self._near_resistance_cb)
        bool_row.addStretch(1)
        ctx_layout.addLayout(bool_row)
        layout.addWidget(ctx_box)

        ind_box = QGroupBox("Indicatori tecnici (0 / vuoto = ignora)")
        ind_box.setStyleSheet(self._groupbox_style())
        ind_layout = QVBoxLayout(ind_box)
        ind_layout.setSpacing(6)
        rsi_row = QHBoxLayout()
        rsi_row.addWidget(QLabel("RSI min:"))
        self._rsi_min_spin = self._make_spin(0, 100, 0)
        rsi_row.addWidget(self._rsi_min_spin)
        rsi_row.addSpacing(12)
        rsi_row.addWidget(QLabel("RSI max:"))
        self._rsi_max_spin = self._make_spin(0, 100, 0)
        rsi_row.addWidget(self._rsi_max_spin)
        rsi_row.addStretch(1)
        ind_layout.addLayout(rsi_row)
        vol_row = QHBoxLayout()
        vol_row.addWidget(QLabel("Volume min relativo:"))
        self._vol_min_spin = self._make_double_spin(0.0, 10.0, 0.0)
        vol_row.addWidget(self._vol_min_spin)
        vol_row.addStretch(1)
        ind_layout.addLayout(vol_row)
        layout.addWidget(ind_box)

        ml_box = QGroupBox("Modello ML (opzionale)")
        ml_box.setStyleSheet(self._groupbox_style())
        ml_layout = QVBoxLayout(ml_box)
        ml_layout.setSpacing(6)
        self._model_enabled_cb = QCheckBox("Abilita condizione modello")
        self._model_enabled_cb.setStyleSheet(f"color: {COLORS['text_primary']}; font-size: 12px;")
        self._model_enabled_cb.toggled.connect(self._on_model_toggled)
        ml_layout.addWidget(self._model_enabled_cb)
        mr = QHBoxLayout()
        mr.addWidget(QLabel("Modello:"))
        self._model_combo = QComboBox()
        self._model_combo.setStyleSheet(self._combo_style())
        self._model_combo.setEnabled(False)
        mr.addWidget(self._model_combo, stretch=1)
        ml_layout.addLayout(mr)
        cr = QHBoxLayout()
        cr.addWidget(QLabel("Previsione richiesta:"))
        self._required_class_combo = QComboBox()
        self._required_class_combo.addItems(["Su (2)", "Giu' (0)", "Laterale (1)"])
        self._required_class_combo.setStyleSheet(self._combo_style())
        self._required_class_combo.setEnabled(False)
        cr.addWidget(self._required_class_combo)
        cr.addStretch(1)
        ml_layout.addLayout(cr)
        layout.addWidget(ml_box)
        layout.addStretch(1)
        self._refresh_model_combo()
        return layout

    def _build_exit_section(self):
        layout = QVBoxLayout()
        layout.setSpacing(10)
        lbl = QLabel("Condizioni di uscita")
        lbl.setStyleSheet(f"color: {COLORS['text_primary']}; font-size: 13px; font-weight: 600;")
        layout.addWidget(lbl)

        exit_box = QGroupBox("Stop loss / Take profit / Scadenza")
        exit_box.setStyleSheet(self._groupbox_style())
        ex = QVBoxLayout(exit_box)
        ex.setSpacing(8)
        sl_row = QHBoxLayout()
        sl_row.addWidget(QLabel("Stop loss (%):"))
        self._sl_spin = self._make_double_spin(0.1, 50.0, 2.0, step=0.5)
        sl_row.addWidget(self._sl_spin)
        sl_row.addStretch(1)
        ex.addLayout(sl_row)
        tp_row = QHBoxLayout()
        tp_row.addWidget(QLabel("Take profit (%):"))
        self._tp_spin = self._make_double_spin(0.1, 100.0, 4.0, step=0.5)
        tp_row.addWidget(self._tp_spin)
        tp_row.addStretch(1)
        ex.addLayout(tp_row)
        mc_row = QHBoxLayout()
        mc_row.addWidget(QLabel("Max candele:"))
        self._max_candles_spin = self._make_spin(1, 500, 20)
        mc_row.addWidget(self._max_candles_spin)
        mc_row.addStretch(1)
        ex.addLayout(mc_row)
        layout.addWidget(exit_box)

        pos_box = QGroupBox("Position sizing")
        pos_box.setStyleSheet(self._groupbox_style())
        pl = QVBoxLayout(pos_box)
        pl.setSpacing(8)
        rr = QHBoxLayout()
        rr.addWidget(QLabel("Rischio per trade (%):"))
        self._risk_spin = self._make_double_spin(0.1, 20.0, 1.0, step=0.5)
        rr.addWidget(self._risk_spin)
        rr.addStretch(1)
        pl.addLayout(rr)
        note = QLabel("Es. rischio 1%, SL 2%: perdi 1% del capitale se tocca lo stop (+ commissioni).")
        note.setWordWrap(True)
        note.setStyleSheet(f"color: {COLORS['text_disabled']}; font-size: 11px;")
        pl.addWidget(note)
        layout.addWidget(pos_box)
        layout.addStretch(1)
        return layout

    def _build_saved_section(self):
        layout = QVBoxLayout()
        layout.setSpacing(8)
        lbl = QLabel("Strategie salvate")
        lbl.setStyleSheet(f"color: {COLORS['text_primary']}; font-size: 14px; font-weight: 600;")
        layout.addWidget(lbl)
        self._strat_table = QTableWidget(0, 5)
        self._strat_table.setHorizontalHeaderLabels(["Nome","Modello","Modificata","",""])
        self._strat_table.verticalHeader().setVisible(False)
        self._strat_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._strat_table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self._strat_table.setShowGrid(False)
        h = self._strat_table.horizontalHeader()
        h.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for c in [1,2]: h.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        for c in [3,4]: h.setSectionResizeMode(c, QHeaderView.ResizeMode.Fixed)
        self._strat_table.setColumnWidth(3, 70)
        self._strat_table.setColumnWidth(4, 70)
        self._strat_table.setMinimumHeight(150)
        self._strat_table.setStyleSheet(self._table_style())
        layout.addWidget(self._strat_table)
        return layout

    def _refresh_saved_strategies(self):
        strategies = list_strategies()
        self._strat_table.setRowCount(len(strategies))
        for row, m in enumerate(strategies):
            date_str = m.modified_at.strftime("%d/%m/%y %H:%M") if m.modified_at else "—"
            for col, text in enumerate([m.name, "✓" if m.has_model else "—", date_str]):
                item = QTableWidgetItem(text)
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self._strat_table.setItem(row, col, item)
            lb = QPushButton("Carica")
            lb.setStyleSheet(self._small_btn_style(COLORS["accent"]))
            lb.clicked.connect(lambda c, sid=m.strategy_id: self._on_load_strategy(sid))
            self._strat_table.setCellWidget(row, 3, lb)
            db = QPushButton("Elimina")
            db.setStyleSheet(self._small_btn_style(COLORS["danger"]))
            db.clicked.connect(lambda c, sid=m.strategy_id: self._on_delete_strategy(sid))
            self._strat_table.setCellWidget(row, 4, db)

    def _ui_to_strategy(self):
        strat = default_strategy()
        strat["name"] = self._name_edit.text().strip() or "Nuova strategia"
        strat["entry"]["patterns"] = [k for k,cb in self._pattern_checks.items() if cb.isChecked()]
        tk = [k for k,_ in TREND_OPTIONS]
        strat["entry"]["context"]["trend"] = tk[self._trend_combo.currentIndex()]
        vk = [k for k,_ in VOLATILITY_OPTIONS]
        strat["entry"]["context"]["volatility"] = vk[self._volatility_combo.currentIndex()]
        strat["entry"]["context"]["near_support"] = True if self._near_support_cb.isChecked() else None
        strat["entry"]["context"]["near_resistance"] = True if self._near_resistance_cb.isChecked() else None
        rmi = self._rsi_min_spin.value()
        strat["entry"]["indicators"]["rsi_min"] = rmi if rmi > 0 else None
        rmx = self._rsi_max_spin.value()
        strat["entry"]["indicators"]["rsi_max"] = rmx if rmx > 0 else None
        vm = self._vol_min_spin.value()
        strat["entry"]["indicators"]["volume_min_relative"] = vm if vm > 0 else None
        strat["entry"]["model"]["enabled"] = self._model_enabled_cb.isChecked()
        if self._model_combo.count() > 0:
            strat["entry"]["model"]["model_id"] = self._model_combo.currentData()
        strat["entry"]["model"]["required_class"] = [2,0,1][self._required_class_combo.currentIndex()]
        strat["exit"]["stop_loss_pct"] = self._sl_spin.value()
        strat["exit"]["take_profit_pct"] = self._tp_spin.value()
        strat["exit"]["max_candles"] = self._max_candles_spin.value()
        strat["position"]["risk_per_trade_pct"] = self._risk_spin.value()
        return strat

    def _strategy_to_ui(self, strat):
        self._name_edit.setText(strat.get("name",""))
        patterns = strat.get("entry",{}).get("patterns",[])
        for k,cb in self._pattern_checks.items(): cb.setChecked(k in patterns)
        ctx = strat.get("entry",{}).get("context",{})
        tk = [k for k,_ in TREND_OPTIONS]
        t = ctx.get("trend","any")
        if t in tk: self._trend_combo.setCurrentIndex(tk.index(t))
        vk = [k for k,_ in VOLATILITY_OPTIONS]
        v = ctx.get("volatility","any")
        if v in vk: self._volatility_combo.setCurrentIndex(vk.index(v))
        self._near_support_cb.setChecked(bool(ctx.get("near_support")))
        self._near_resistance_cb.setChecked(bool(ctx.get("near_resistance")))
        ind = strat.get("entry",{}).get("indicators",{})
        self._rsi_min_spin.setValue(ind.get("rsi_min") or 0)
        self._rsi_max_spin.setValue(ind.get("rsi_max") or 0)
        self._vol_min_spin.setValue(ind.get("volume_min_relative") or 0.0)
        mc = strat.get("entry",{}).get("model",{})
        self._model_enabled_cb.setChecked(bool(mc.get("enabled")))
        self._on_model_toggled(bool(mc.get("enabled")))
        mid = mc.get("model_id")
        if mid:
            for i in range(self._model_combo.count()):
                if self._model_combo.itemData(i) == mid:
                    self._model_combo.setCurrentIndex(i); break
        self._required_class_combo.setCurrentIndex({2:0,0:1,1:2}.get(mc.get("required_class",2),0))
        ex = strat.get("exit",{})
        self._sl_spin.setValue(ex.get("stop_loss_pct",2.0))
        self._tp_spin.setValue(ex.get("take_profit_pct",4.0))
        self._max_candles_spin.setValue(ex.get("max_candles",20))
        self._risk_spin.setValue(strat.get("position",{}).get("risk_per_trade_pct",1.0))

    def _on_save(self):
        strat = self._ui_to_strategy()
        self._current_strategy_id = save_strategy(strat, self._current_strategy_id)
        self._status_label.setText(f"Strategia '{strat['name']}' salvata.")
        self._refresh_saved_strategies()

    def _on_new(self):
        self._current_strategy_id = None
        self._strategy_to_ui(default_strategy())
        self._status_label.setText("Nuova strategia pronta per la configurazione.")

    def _on_load_strategy(self, sid):
        strat = load_strategy(sid)
        if strat is None:
            self._status_label.setText("Impossibile caricare la strategia.")
            return
        self._current_strategy_id = sid
        self._strategy_to_ui(strat)
        self._status_label.setText(f"Strategia '{strat.get('name','')}' caricata.")

    def _on_delete_strategy(self, sid):
        reply = QMessageBox.question(self, "Conferma", "Eliminare questa strategia?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if reply == QMessageBox.StandardButton.Yes:
            delete_strategy(sid)
            if self._current_strategy_id == sid:
                self._current_strategy_id = None
            self._refresh_saved_strategies()

    def _on_model_toggled(self, enabled):
        self._model_combo.setEnabled(enabled)
        self._required_class_combo.setEnabled(enabled)

    def _refresh_model_combo(self):
        self._model_combo.clear()
        for m in list_models():
            self._model_combo.addItem(f"{m.symbol} {m.timeframe} h{m.horizon} ({m.accuracy:.1%})", m.model_id)

    def showEvent(self, event):
        super().showEvent(event)
        self._refresh_model_combo()
        self._refresh_saved_strategies()

    def _labeled_combo(self, lbl, options, attr):
        row = QHBoxLayout()
        row.addWidget(QLabel(lbl))
        cb = QComboBox()
        for k,d in options: cb.addItem(d,k)
        cb.setStyleSheet(self._combo_style())
        setattr(self, attr, cb)
        row.addWidget(cb)
        row.addStretch(1)
        return row

    def _make_spin(self, mn, mx, val):
        s = QSpinBox(); s.setRange(mn,mx); s.setValue(val); s.setStyleSheet(self._spin_style()); return s

    def _make_double_spin(self, mn, mx, val, step=0.1):
        s = QDoubleSpinBox(); s.setRange(mn,mx); s.setValue(val); s.setSingleStep(step)
        s.setDecimals(1); s.setStyleSheet(self._spin_style()); return s

    def _input_style(self): return f"QLineEdit {{background:{COLORS['bg_elevated']};border:1px solid {COLORS['border']};border-radius:6px;padding:6px 8px;color:{COLORS['text_primary']};font-size:12.5px;}}"
    def _combo_style(self): return f"QComboBox {{background:{COLORS['bg_elevated']};border:1px solid {COLORS['border']};border-radius:6px;padding:4px 8px;color:{COLORS['text_primary']};font-size:12px;}}"
    def _spin_style(self): return f"QSpinBox,QDoubleSpinBox {{background:{COLORS['bg_elevated']};border:1px solid {COLORS['border']};border-radius:6px;padding:4px 8px;color:{COLORS['text_primary']};font-size:12px;}}"
    def _groupbox_style(self): return f"QGroupBox {{color:{COLORS['text_secondary']};font-size:11.5px;border:1px solid {COLORS['border']};border-radius:6px;margin-top:8px;padding:8px;}}QGroupBox::title{{subcontrol-origin:margin;left:8px;padding:0 4px;}}"
    def _table_style(self): return f"QTableWidget {{background:{COLORS['bg_elevated']};border:1px solid {COLORS['border']};border-radius:8px;}}QHeaderView::section{{background:{COLORS['bg_secondary']};color:{COLORS['text_secondary']};border:none;padding:6px;font-size:11px;}}QTableWidget::item{{padding:4px;color:{COLORS['text_primary']};font-size:12px;}}"
    def _primary_btn_style(self): return f"QPushButton{{background:{COLORS['accent']};color:white;border:none;border-radius:6px;padding:7px 16px;font-weight:600;font-size:12.5px;}}QPushButton:hover{{background:{COLORS['accent_hover']};}}"
    def _secondary_btn_style(self): return f"QPushButton{{background:transparent;color:{COLORS['text_secondary']};border:1px solid {COLORS['border']};border-radius:6px;padding:7px 14px;font-size:12.5px;}}QPushButton:hover{{background:{COLORS['bg_hover']};color:{COLORS['text_primary']};}}"
    def _small_btn_style(self,c): return f"QPushButton{{background:transparent;color:{c};border:1px solid {c};border-radius:4px;font-size:11px;padding:2px 6px;}}QPushButton:hover{{background:{c};color:white;}}"
