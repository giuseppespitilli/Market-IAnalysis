"""
status_bar.py
--------------
Barra informativa in basso, alta una riga, larga quanto la pagina centrale.

Mostra in tempo reale (quando i dati reali saranno collegati):
  - stato della connessione a Binance (on/off)
  - capitale totale del conto
  - percentuale di capitale attualmente investita
  - modalità operativa attiva (Notifica / Automatica)
  - orario dell'ultimo aggiornamento dati

Per ora i valori sono placeholder statici: la barra è già pronta per
essere aggiornata in futuro tramite i metodi pubblici `set_*`.
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget, QHBoxLayout, QLabel, QFrame

from styles.theme import COLORS, METRICS, FONT_SIZE_SMALL


class StatusBar(QWidget):

    def __init__(self, parent=None):
        super().__init__(parent)

        self.setObjectName("StatusBar")
        self.setFixedHeight(METRICS["status_bar_height"])
        self.setStyleSheet(f"""
            #StatusBar {{
                background-color: {COLORS['bg_secondary']};
                border-top: 1px solid {COLORS['border']};
            }}
        """)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 0, 14, 0)
        layout.setSpacing(0)

        # --- Connessione ---
        self._connection_dot = QLabel("●")
        self._connection_dot.setStyleSheet(f"color: {COLORS['danger']}; font-size: 12px;")
        self._connection_label = QLabel("Disconnesso")
        layout.addWidget(self._connection_dot)
        layout.addSpacing(6)
        layout.addWidget(self._connection_label)

        layout.addWidget(self._make_separator())

        # --- Capitale conto ---
        self._balance_label = QLabel("Capitale: --")
        layout.addWidget(self._balance_label)

        layout.addWidget(self._make_separator())

        # --- Percentuale investita ---
        self._invested_label = QLabel("Investito: --")
        layout.addWidget(self._invested_label)

        layout.addWidget(self._make_separator())

        # --- Modalità operativa ---
        self._mode_label = QLabel("Modalità: Notifica")
        layout.addWidget(self._mode_label)

        # Spazio elastico: spinge il campo "ultimo aggiornamento" a destra
        layout.addStretch(1)

        # --- Ultimo aggiornamento ---
        self._last_update_label = QLabel("Ultimo aggiornamento: --")
        layout.addWidget(self._last_update_label)

        self._apply_label_styles()

    # ------------------------------------------------------------------
    def _make_separator(self) -> QFrame:
        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.VLine)
        sep.setFixedHeight(14)
        sep.setStyleSheet(f"color: {COLORS['border']};")
        # Margine orizzontale attorno al separatore tramite un piccolo trucco:
        # lo incapsuliamo in un layout con spacing aggiunto dal chiamante.
        wrapper_layout_margin = 10
        sep.setContentsMargins(wrapper_layout_margin, 0, wrapper_layout_margin, 0)
        return sep

    def _apply_label_styles(self):
        labels = [
            self._connection_label,
            self._balance_label,
            self._invested_label,
            self._mode_label,
            self._last_update_label,
        ]
        for lbl in labels:
            lbl.setStyleSheet(f"""
                color: {COLORS['text_secondary']};
                font-size: {FONT_SIZE_SMALL}px;
                padding: 0 10px;
            """)

    # ------------------------------------------------------------------
    # Metodi pubblici di aggiornamento (da usare quando colleghiamo i dati reali)
    # ------------------------------------------------------------------
    def set_connection_status(self, connected: bool):
        if connected:
            self._connection_dot.setStyleSheet(f"color: {COLORS['success']}; font-size: 12px;")
            self._connection_label.setText("Connesso")
        else:
            self._connection_dot.setStyleSheet(f"color: {COLORS['danger']}; font-size: 12px;")
            self._connection_label.setText("Disconnesso")

    def set_balance(self, value: str):
        self._balance_label.setText(f"Capitale: {value}")

    def set_invested_percentage(self, percentage: float):
        self._invested_label.setText(f"Investito: {percentage:.1f}%")

    def set_mode(self, mode_text: str):
        self._mode_label.setText(f"Modalità: {mode_text}")

    def set_last_update(self, timestamp_text: str):
        self._last_update_label.setText(f"Ultimo aggiornamento: {timestamp_text}")
