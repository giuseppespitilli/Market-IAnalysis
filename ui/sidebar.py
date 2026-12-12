"""
sidebar.py
----------
Menu laterale collassabile (icona + testo <-> sole icone), stile
VS Code / Discord.

Espone il segnale `page_selected(str)` emesso quando l'utente clicca
una voce di menu, con la chiave identificativa della pagina da mostrare
nel frame centrale.
"""

from PySide6.QtCore import Qt, Signal, QPropertyAnimation, QEasingCurve
from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QPushButton,
    QLabel,
    QButtonGroup,
    QSizePolicy,
)

from styles.theme import COLORS, METRICS, FONT_SIZE_TITLE
from ui.icon_utils import load_colored_icon


# Definizione delle voci di menu: (chiave_pagina, etichetta, file_icona)
# La chiave_pagina viene usata per identificare la pagina nello stack
# del frame centrale (vedi main_window.py).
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

    page_selected = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)

        self._expanded = True
        self._menu_buttons = {}  # page_key -> QPushButton

        self.setObjectName("Sidebar")
        self.setMinimumWidth(METRICS["sidebar_width_expanded"])
        self.setMaximumWidth(METRICS["sidebar_width_expanded"])
        self.setStyleSheet(f"""
            #Sidebar {{
                background-color: {COLORS['bg_secondary']};
                border-right: 1px solid {COLORS['border']};
            }}
        """)

        self._main_layout = QVBoxLayout(self)
        self._main_layout.setContentsMargins(0, 0, 0, 0)
        self._main_layout.setSpacing(0)

        self._build_header()
        self._build_menu()

        # Spazio elastico tra il menu e il fondo della sidebar,
        # così le voci restano ancorate in alto.
        self._main_layout.addStretch(1)

        # Animazione usata per il collasso/espansione fluido della larghezza.
        # Si anima una proprietà "fittizia" (minimumWidth) e ad ogni passo
        # si aggiorna anche maximumWidth allo stesso valore tramite
        # valueChanged, così la sidebar ha sempre una larghezza fissa
        # univoca durante la transizione (niente conflitto min/max).
        self._animation = QPropertyAnimation(self, b"minimumWidth")
        self._animation.setDuration(180)
        self._animation.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self._animation.valueChanged.connect(self.setMaximumWidth)

        # Seleziona "dashboard" come voce iniziale attiva.
        self._set_active_button("dashboard")

    # ------------------------------------------------------------------
    # Costruzione header (logo + bottone collassa/espandi)
    # ------------------------------------------------------------------
    def _build_header(self):
        header = QWidget()
        header.setFixedHeight(56)
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(16, 0, 12, 0)
        header_layout.setSpacing(10)

        self._logo_icon = QLabel()
        self._logo_icon.setPixmap(
            load_colored_icon("logo.svg", COLORS["accent"], 24).pixmap(24, 24)
        )
        header_layout.addWidget(self._logo_icon)

        self._title_label = QLabel("CryptoTrader")
        self._title_label.setStyleSheet(f"""
            color: {COLORS['text_primary']};
            font-size: {FONT_SIZE_TITLE}px;
            font-weight: 600;
        """)
        header_layout.addWidget(self._title_label)

        header_layout.addStretch(1)

        self._toggle_btn = QPushButton()
        self._toggle_btn.setFixedSize(28, 28)
        self._toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._toggle_btn.setIcon(
            load_colored_icon("collapse.svg", COLORS["text_secondary"], 18)
        )
        self._toggle_btn.setStyleSheet(self._toggle_button_stylesheet())
        self._toggle_btn.clicked.connect(self.toggle_collapsed)
        header_layout.addWidget(self._toggle_btn)

        self._main_layout.addWidget(header)

        # Linea separatrice sottile sotto l'header
        separator = QWidget()
        separator.setFixedHeight(1)
        separator.setStyleSheet(f"background-color: {COLORS['border']};")
        self._main_layout.addWidget(separator)
        self._main_layout.addSpacing(8)

    def _toggle_button_stylesheet(self) -> str:
        return f"""
            QPushButton {{
                background-color: transparent;
                border: none;
                border-radius: 6px;
            }}
            QPushButton:hover {{
                background-color: {COLORS['bg_hover']};
            }}
        """

    # ------------------------------------------------------------------
    # Costruzione voci di menu
    # ------------------------------------------------------------------
    def _build_menu(self):
        self._button_group = QButtonGroup(self)
        self._button_group.setExclusive(True)

        for page_key, label_text, icon_file in MENU_ITEMS:
            btn = self._create_menu_button(page_key, label_text, icon_file)
            self._menu_buttons[page_key] = btn
            self._button_group.addButton(btn)
            self._main_layout.addWidget(btn)

    def _create_menu_button(self, page_key: str, label_text: str, icon_file: str) -> QPushButton:
        btn = QPushButton(f"   {label_text}")
        btn.setCheckable(True)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setFixedHeight(42)
        btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        btn.setIcon(load_colored_icon(icon_file, COLORS["text_secondary"], METRICS["icon_size"]))
        btn.setProperty("page_key", page_key)
        btn.setProperty("icon_file", icon_file)
        btn.setStyleSheet(self._menu_button_stylesheet())
        btn.setLayoutDirection(Qt.LayoutDirection.LeftToRight)

        btn.clicked.connect(lambda checked, key=page_key: self._on_menu_clicked(key))

        return btn

    def _menu_button_stylesheet(self) -> str:
        return f"""
            QPushButton {{
                background-color: transparent;
                border: none;
                text-align: left;
                padding-left: 14px;
                color: {COLORS['text_secondary']};
                font-size: 13px;
            }}
            QPushButton:hover {{
                background-color: {COLORS['bg_hover']};
                color: {COLORS['text_primary']};
            }}
            QPushButton:checked {{
                background-color: {COLORS['bg_active']};
                color: {COLORS['text_primary']};
                border-left: 3px solid {COLORS['accent']};
                padding-left: 11px;
            }}
        """

    # ------------------------------------------------------------------
    # Gestione click / stato attivo
    # ------------------------------------------------------------------
    def _on_menu_clicked(self, page_key: str):
        self._set_active_button(page_key)
        self.page_selected.emit(page_key)

    def _set_active_button(self, page_key: str):
        """Imposta come selezionato (checked) il bottone corrispondente
        alla pagina indicata, e aggiorna il colore delle icone così che
        la voce attiva risulti evidenziata anche nell'icona, non solo
        nello sfondo."""
        for key, btn in self._menu_buttons.items():
            is_active = key == page_key
            btn.setChecked(is_active)
            icon_color = COLORS["accent"] if is_active else COLORS["text_secondary"]
            icon_file = btn.property("icon_file")
            btn.setIcon(load_colored_icon(icon_file, icon_color, METRICS["icon_size"]))

    # ------------------------------------------------------------------
    # Collasso / espansione
    # ------------------------------------------------------------------
    def toggle_collapsed(self):
        self._expanded = not self._expanded

        target_width = (
            METRICS["sidebar_width_expanded"]
            if self._expanded
            else METRICS["sidebar_width_collapsed"]
        )

        self._animation.stop()
        self._animation.setStartValue(self.width())
        self._animation.setEndValue(target_width)
        self._animation.start()

        self._title_label.setVisible(self._expanded)

        for page_key, btn in self._menu_buttons.items():
            label_text = next(
                (lbl for k, lbl, _ in MENU_ITEMS if k == page_key), ""
            )
            if self._expanded:
                btn.setText(f"   {label_text}")
            else:
                btn.setText("")
