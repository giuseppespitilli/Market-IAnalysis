"""
sidebar.py
-----------
Sidebar di navigazione con voci di menu e logo.
"""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel, QFrame,
)
from PySide6.QtGui import QIcon
from ui.icon_utils import load_svg_icon
from styles.theme import COLORS

MENU_ITEMS = [
    ("dashboard", "Dashboard", "dashboard.svg"),
    ("markets", "Mercati", "markets.svg"),
    ("historical_data", "Dati Storici", "database.svg"),
    ("analysis", "Analisi", "analysis.svg"),
    ("models", "Modelli", "models.svg"),
    ("strategies", "Strategie", "strategies.svg"),
    ("backtesting", "Backtesting", "backtesting.svg"),
    ("portfolio", "Portfolio", "portfolio.svg"),
    ("alerts", "Notifiche", "alerts.svg"),
    ("settings", "Impostazioni", "settings.svg"),
]


class Sidebar(QWidget):

    page_requested = Signal(str)
    collapse_toggled = Signal(bool)

    EXPANDED_WIDTH = 200
    COLLAPSED_WIDTH = 56

    def __init__(self, parent=None):
        super().__init__(parent)
        self._collapsed = False
        self._buttons = {}
        self._active_page = None
        self._build_ui()
        self.setFixedWidth(self.EXPANDED_WIDTH)

    def _build_ui(self):
        self.setStyleSheet(f"background-color: {COLORS['bg_secondary']};")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Header con logo e pulsante collapse
        header = QFrame()
        header.setFixedHeight(56)
        header.setStyleSheet(f"background-color: {COLORS['bg_secondary']}; border-bottom: 1px solid {COLORS['border']};")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(12, 0, 8, 0)
        header_layout.setSpacing(8)

        self._logo_label = QLabel("CryptoTrader")
        self._logo_label.setStyleSheet(f"color: {COLORS['text_primary']}; font-size: 14px; font-weight: 700;")
        header_layout.addWidget(self._logo_label)
        header_layout.addStretch(1)

        self._collapse_btn = QPushButton()
        self._collapse_btn.setFixedSize(28, 28)
        self._collapse_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._collapse_btn.setStyleSheet(f"""
            QPushButton {{
                background: transparent; border: none;
                border-radius: 4px; color: {COLORS['text_secondary']};
            }}
            QPushButton:hover {{ background: {COLORS['bg_hover']}; }}
        """)
        collapse_icon = load_svg_icon("collapse.svg", COLORS['text_secondary'])
        if collapse_icon:
            self._collapse_btn.setIcon(collapse_icon)
        else:
            self._collapse_btn.setText("◀")
        self._collapse_btn.clicked.connect(self._toggle_collapse)
        header_layout.addWidget(self._collapse_btn)
        layout.addWidget(header)

        # Voci di menu
        for key, label, icon_file in MENU_ITEMS:
            btn = self._make_menu_button(key, label, icon_file)
            self._buttons[key] = btn
            layout.addWidget(btn)

        layout.addStretch(1)

    def _make_menu_button(self, key: str, label: str, icon_file: str) -> QPushButton:
        btn = QPushButton(f"  {label}")
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setFixedHeight(42)
        btn.setCheckable(True)
        icon = load_svg_icon(icon_file, COLORS['text_secondary'])
        if icon:
            btn.setIcon(icon)
        btn.setStyleSheet(self._btn_style())
        btn.clicked.connect(lambda checked, k=key: self._on_btn_clicked(k))
        return btn

    def _on_btn_clicked(self, key: str):
        self.set_active(key)
        self.page_requested.emit(key)

    def set_active(self, key: str):
        for k, btn in self._buttons.items():
            btn.setChecked(k == key)
            icon_file = next((item[2] for item in MENU_ITEMS if item[0] == k), None)
            if icon_file:
                color = COLORS['accent'] if k == key else COLORS['text_secondary']
                icon = load_svg_icon(icon_file, color)
                if icon:
                    btn.setIcon(icon)
        self._active_page = key

    def _toggle_collapse(self):
        self._collapsed = not self._collapsed
        self.setFixedWidth(self.COLLAPSED_WIDTH if self._collapsed else self.EXPANDED_WIDTH)
        self._logo_label.setVisible(not self._collapsed)
        for btn in self._buttons.values():
            if self._collapsed:
                btn.setText("")
            else:
                key = next((k for k, b in self._buttons.items() if b == btn), "")
                label = next((item[1] for item in MENU_ITEMS if item[0] == key), "")
                btn.setText(f"  {label}")
        self.collapse_toggled.emit(self._collapsed)

    def _btn_style(self):
        return f"""
            QPushButton {{
                background: transparent;
                color: {COLORS['text_secondary']};
                border: none;
                border-radius: 0;
                text-align: left;
                padding-left: 12px;
                font-size: 13px;
            }}
            QPushButton:hover {{
                background: {COLORS['bg_hover']};
                color: {COLORS['text_primary']};
            }}
            QPushButton:checked {{
                background: {COLORS['bg_hover']};
                color: {COLORS['accent']};
                border-left: 3px solid {COLORS['accent']};
            }}
        """
