"""
api_keys_dialog.py
---------------------
Finestra di dialogo modale per inserire le chiavi API di Binance.

Le chiavi inserite vengono salvate tramite core.config_manager nel file
~/.cryptotrader/config.env (fuori dalla cartella del progetto). Il
campo del secret usa l'echo "Password" di Qt, così il valore non è
leggibile a video durante la digitazione.
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QMessageBox,
)

from styles.theme import COLORS
from core.config_manager import save_credentials


class ApiKeysDialog(QDialog):
    """Dialog modale per l'inserimento delle chiavi API Spot di Binance."""

    def __init__(self, parent=None):
        super().__init__(parent)

        self.setWindowTitle("Configura chiavi API Binance")
        self.setMinimumWidth(420)
        self.setStyleSheet(f"""
            QDialog {{
                background-color: {COLORS['bg_elevated']};
            }}
            QLabel {{
                color: {COLORS['text_primary']};
            }}
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(12)

        info_label = QLabel(
            "Le chiavi verranno salvate solo sul tuo computer, in una "
            "cartella personale fuori dal progetto. Assicurati che la "
            "chiave NON abbia il permesso di prelievo (Withdrawals) attivo."
        )
        info_label.setWordWrap(True)
        info_label.setStyleSheet(f"color: {COLORS['text_secondary']}; font-size: 12px;")
        layout.addWidget(info_label)

        layout.addSpacing(8)

        layout.addWidget(QLabel("API Key"))
        self._api_key_input = QLineEdit()
        self._api_key_input.setPlaceholderText("Inserisci la tua API Key")
        self._style_input(self._api_key_input)
        layout.addWidget(self._api_key_input)

        layout.addWidget(QLabel("API Secret"))
        self._api_secret_input = QLineEdit()
        self._api_secret_input.setPlaceholderText("Inserisci il tuo API Secret")
        self._api_secret_input.setEchoMode(QLineEdit.EchoMode.Password)
        self._style_input(self._api_secret_input)
        layout.addWidget(self._api_secret_input)

        layout.addSpacing(12)

        button_row = QHBoxLayout()
        button_row.addStretch(1)

        cancel_btn = QPushButton("Annulla")
        cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel_btn.setStyleSheet(self._secondary_button_stylesheet())
        cancel_btn.clicked.connect(self.reject)
        button_row.addWidget(cancel_btn)

        save_btn = QPushButton("Salva e connetti")
        save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_btn.setStyleSheet(self._primary_button_stylesheet())
        save_btn.clicked.connect(self._on_save_clicked)
        button_row.addWidget(save_btn)

        layout.addLayout(button_row)

    def _style_input(self, line_edit: QLineEdit):
        line_edit.setStyleSheet(f"""
            QLineEdit {{
                background-color: {COLORS['bg_primary']};
                border: 1px solid {COLORS['border']};
                border-radius: 6px;
                padding: 8px 10px;
                color: {COLORS['text_primary']};
            }}
            QLineEdit:focus {{
                border: 1px solid {COLORS['accent']};
            }}
        """)

    def _primary_button_stylesheet(self) -> str:
        return f"""
            QPushButton {{
                background-color: {COLORS['accent']};
                color: white;
                border: none;
                border-radius: 6px;
                padding: 8px 18px;
                font-weight: 600;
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
                padding: 8px 18px;
            }}
            QPushButton:hover {{
                background-color: {COLORS['bg_hover']};
                color: {COLORS['text_primary']};
            }}
        """

    def _on_save_clicked(self):
        api_key = self._api_key_input.text().strip()
        api_secret = self._api_secret_input.text().strip()

        if not api_key or not api_secret:
            QMessageBox.warning(
                self,
                "Campi mancanti",
                "Inserisci sia la API Key che l'API Secret.",
            )
            return

        save_credentials(api_key, api_secret)
        self.accept()
