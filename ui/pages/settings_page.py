"""
settings_page.py
-------------------
Impostazioni generali.

Per ora contiene:
  - Toggle "Calcola variazione 1h sulla watchlist": quando attivo, la
    pagina Mercati calcola anche la variazione nell'ultima ora per le
    sole coppie in watchlist (oltre alla variazione 24h su tutto il
    mercato, sempre attiva e leggera). Disattivato di default, per
    restare il più leggeri possibile sulle chiamate API finché
    l'utente non lo richiede esplicitamente.

In futuro: chiavi API (gestione/rimozione), modalità operativa
notifica/automatica, percentuali di rischio globali.
"""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame, QVBoxLayout, QHBoxLayout, QLabel, QCheckBox,
    QLineEdit, QPushButton, QMessageBox,
)

from styles.theme import COLORS
from ui.pages.base_page import BasePage
from core.preferences_manager import load_preferences, set_preference
from core.config_manager import (
    load_telegram_credentials,
    save_telegram_credentials,
    telegram_credentials_exist,
)
from core.notification_worker import NotificationController
from core.chat_id_lookup_worker import ChatIdLookupController


class SettingsPage(BasePage):

    # Emesso quando il toggle della variazione 1h cambia, così la
    # pagina Mercati (se già costruita) può reagire subito senza
    # bisogno di essere ricaricata.
    hourly_change_preference_changed = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(
            title="Impostazioni",
            subtitle="Connessione a Binance, modalità operativa e preferenze.",
            parent=parent,
        )

        self._notification_controller = None
        self._chat_id_lookup_controller = None

        self._build_market_data_section()
        self._build_notifications_section()

    def _build_market_data_section(self):
        card = QFrame()
        card.setStyleSheet(f"""
            QFrame {{
                background-color: {COLORS['bg_elevated']};
                border: 1px solid {COLORS['border']};
                border-radius: 10px;
            }}
        """)

        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(10)

        section_title = QLabel("Dati di mercato")
        section_title.setStyleSheet(f"""
            color: {COLORS['text_primary']};
            font-size: 14px;
            font-weight: 600;
        """)
        layout.addWidget(section_title)

        toggle_row = QHBoxLayout()
        toggle_row.setSpacing(10)

        self._hourly_checkbox = QCheckBox("Calcola variazione 1h sulla watchlist")
        self._hourly_checkbox.setStyleSheet(f"""
            QCheckBox {{
                color: {COLORS['text_primary']};
                font-size: 13px;
            }}
        """)
        preferences = load_preferences()
        self._hourly_checkbox.setChecked(bool(preferences.get("enable_hourly_change", False)))
        self._hourly_checkbox.stateChanged.connect(self._on_hourly_toggle_changed)
        toggle_row.addWidget(self._hourly_checkbox)
        toggle_row.addStretch(1)

        layout.addLayout(toggle_row)

        note_label = QLabel(
            "Se attivo, oltre alla variazione 24h (sempre mostrata, leggera per le "
            "API di Binance), la pagina Mercati calcolerà anche la variazione "
            "nell'ultima ora, ma SOLO per le coppie presenti nella tua watchlist "
            "personale — mai su tutto il mercato. Questo richiede una chiamata "
            "API per ogni coppia in watchlist, quindi conviene lasciarlo "
            "disattivato se hai una watchlist molto lunga o se vuoi ridurre al "
            "minimo le chiamate verso Binance."
        )
        note_label.setWordWrap(True)
        note_label.setStyleSheet(f"""
            color: {COLORS['text_secondary']};
            font-size: 12px;
        """)
        layout.addWidget(note_label)

        self.add_content_widget(card)

    def _on_hourly_toggle_changed(self, state):
        is_enabled = self._hourly_checkbox.isChecked()
        set_preference("enable_hourly_change", is_enabled)
        self.hourly_change_preference_changed.emit(is_enabled)

    # ------------------------------------------------------------------
    # Sezione Notifiche (Telegram)
    # ------------------------------------------------------------------
    def _build_notifications_section(self):
        card = QFrame()
        card.setStyleSheet(f"""
            QFrame {{
                background-color: {COLORS['bg_elevated']};
                border: 1px solid {COLORS['border']};
                border-radius: 10px;
            }}
        """)

        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(10)

        section_title = QLabel("Notifiche")
        section_title.setStyleSheet(f"""
            color: {COLORS['text_primary']};
            font-size: 14px;
            font-weight: 600;
        """)
        layout.addWidget(section_title)

        # --- Interruttore generale ---
        toggle_row = QHBoxLayout()
        toggle_row.setSpacing(10)

        self._notifications_checkbox = QCheckBox("Notifiche attive")
        self._notifications_checkbox.setStyleSheet(f"""
            QCheckBox {{
                color: {COLORS['text_primary']};
                font-size: 13px;
            }}
        """)
        preferences = load_preferences()
        self._notifications_checkbox.setChecked(bool(preferences.get("notifications_enabled", False)))
        self._notifications_checkbox.stateChanged.connect(self._on_notifications_toggle_changed)
        toggle_row.addWidget(self._notifications_checkbox)
        toggle_row.addStretch(1)
        layout.addLayout(toggle_row)

        note_label = QLabel(
            "Quando attivo, l'app può inviarti notifiche su Telegram (oggi solo "
            "il messaggio di prova qui sotto; in futuro anche i segnali di "
            "buy/sell). Se disattivato, nessuna notifica viene inviata, anche "
            "se il bot è configurato."
        )
        note_label.setWordWrap(True)
        note_label.setStyleSheet(f"color: {COLORS['text_secondary']}; font-size: 12px;")
        layout.addWidget(note_label)

        layout.addSpacing(6)

        # --- Istruzioni rapide ---
        instructions_label = QLabel(
            "1) Su Telegram cerca @BotFather e crea un bot con /newbot.  "
            "2) Apri una chat col tuo bot e mandagli un messaggio qualsiasi.  "
            "3) Inserisci qui sotto il token ricevuto da BotFather e premi "
            "\"Recupera Chat ID automaticamente\"."
        )
        instructions_label.setWordWrap(True)
        instructions_label.setStyleSheet(f"color: {COLORS['text_secondary']}; font-size: 11.5px;")
        layout.addWidget(instructions_label)

        # --- Campo token ---
        layout.addWidget(self._make_field_label("Token del bot"))
        self._token_input = QLineEdit()
        self._token_input.setPlaceholderText("Es. 123456789:ABCdefGhIJKlmNoPQRstuVWXyz")
        self._token_input.setEchoMode(QLineEdit.EchoMode.Password)
        self._style_input(self._token_input)
        layout.addWidget(self._token_input)

        # --- Campo chat_id + pulsante recupero automatico ---
        layout.addWidget(self._make_field_label("Chat ID"))
        chat_id_row = QHBoxLayout()
        chat_id_row.setSpacing(8)

        self._chat_id_input = QLineEdit()
        self._chat_id_input.setPlaceholderText("Es. 987654321")
        self._style_input(self._chat_id_input)
        chat_id_row.addWidget(self._chat_id_input)

        self._lookup_chat_id_btn = QPushButton("Recupera automaticamente")
        self._lookup_chat_id_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._lookup_chat_id_btn.setStyleSheet(self._secondary_button_stylesheet())
        self._lookup_chat_id_btn.clicked.connect(self._on_lookup_chat_id_clicked)
        chat_id_row.addWidget(self._lookup_chat_id_btn)

        layout.addLayout(chat_id_row)

        # Precarico i campi se esistono già credenziali salvate.
        existing = load_telegram_credentials()
        if existing is not None:
            self._token_input.setText(existing.bot_token)
            self._chat_id_input.setText(existing.chat_id)

        layout.addSpacing(6)

        # --- Riga pulsanti: Salva + Invia notifica di prova ---
        action_row = QHBoxLayout()
        action_row.setSpacing(10)

        self._save_telegram_btn = QPushButton("Salva credenziali")
        self._save_telegram_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._save_telegram_btn.setStyleSheet(self._primary_button_stylesheet())
        self._save_telegram_btn.clicked.connect(self._on_save_telegram_clicked)
        action_row.addWidget(self._save_telegram_btn)

        self._test_notification_btn = QPushButton("Invia notifica di prova")
        self._test_notification_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._test_notification_btn.setStyleSheet(self._secondary_button_stylesheet())
        self._test_notification_btn.clicked.connect(self._on_test_notification_clicked)
        self._test_notification_btn.setEnabled(telegram_credentials_exist())
        action_row.addWidget(self._test_notification_btn)

        action_row.addStretch(1)
        layout.addLayout(action_row)

        self._telegram_status_label = QLabel("")
        self._telegram_status_label.setWordWrap(True)
        self._telegram_status_label.setStyleSheet(f"color: {COLORS['text_secondary']}; font-size: 11.5px;")
        layout.addWidget(self._telegram_status_label)

        self.add_content_widget(card)

    def _make_field_label(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setStyleSheet(f"color: {COLORS['text_primary']}; font-size: 12.5px; font-weight: 600;")
        return label

    def _style_input(self, line_edit: QLineEdit):
        line_edit.setStyleSheet(f"""
            QLineEdit {{
                background-color: {COLORS['bg_primary']};
                border: 1px solid {COLORS['border']};
                border-radius: 6px;
                padding: 7px 9px;
                color: {COLORS['text_primary']};
                font-size: 12.5px;
            }}
            QLineEdit:focus {{
                border: 1px solid {COLORS['accent']};
            }}
        """)

    def _on_notifications_toggle_changed(self, state):
        is_enabled = self._notifications_checkbox.isChecked()
        set_preference("notifications_enabled", is_enabled)

    def _on_lookup_chat_id_clicked(self):
        bot_token = self._token_input.text().strip()
        if not bot_token:
            self._telegram_status_label.setText(
                "Inserisci prima il token del bot, poi prova a recuperare il Chat ID."
            )
            return

        self._lookup_chat_id_btn.setEnabled(False)
        self._telegram_status_label.setText("Ricerca del Chat ID in corso...")

        self._chat_id_lookup_controller = ChatIdLookupController(bot_token, parent=self)
        self._chat_id_lookup_controller.finished.connect(self._on_chat_id_lookup_finished)
        self._chat_id_lookup_controller.start()

    def _on_chat_id_lookup_finished(self, result):
        self._lookup_chat_id_btn.setEnabled(True)

        if result.success:
            self._chat_id_input.setText(result.chat_id)
            self._telegram_status_label.setText(
                f"Chat ID recuperato: {result.chat_id}. Premi \"Salva credenziali\" per confermare."
            )
        else:
            self._telegram_status_label.setText(result.message)

    def _on_save_telegram_clicked(self):
        bot_token = self._token_input.text().strip()
        chat_id = self._chat_id_input.text().strip()

        if not bot_token or not chat_id:
            QMessageBox.warning(
                self,
                "Campi mancanti",
                "Inserisci sia il token del bot che il Chat ID prima di salvare.",
            )
            return

        save_telegram_credentials(bot_token, chat_id)
        self._test_notification_btn.setEnabled(True)
        self._telegram_status_label.setText("Credenziali Telegram salvate.")

    def _on_test_notification_clicked(self):
        self._test_notification_btn.setEnabled(False)
        self._telegram_status_label.setText("Invio notifica di prova in corso...")

        self._notification_controller = NotificationController(
            "🔔 Notifica di prova da CryptoTrader: il canale funziona correttamente.",
            parent=self,
        )
        self._notification_controller.finished.connect(self._on_test_notification_finished)
        self._notification_controller.start()

    def _on_test_notification_finished(self, result):
        self._test_notification_btn.setEnabled(True)
        self._telegram_status_label.setText(result.message)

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
                padding: 7px 14px;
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
