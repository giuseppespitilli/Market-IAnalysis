"""
dashboard_page.py
------------------
Panoramica generale. In questa fase gestisce il rilevamento delle
chiavi API Binance e la connessione al conto:

  - Se ~/.cryptotrader/config.env esiste: mostra il pulsante "Connetti"
    e, una volta connesso, lo stato del conto.
  - Se non esiste: mostra un messaggio chiaro e il pulsante
    "Configura chiavi API", che apre il dialog per inserirle.

La connessione vera e propria viene eseguita in background tramite
ConnectionController, per non bloccare l'interfaccia durante la
chiamata di rete.
"""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame

from styles.theme import COLORS
from ui.pages.base_page import BasePage
from ui.dialogs.api_keys_dialog import ApiKeysDialog

from core.config_manager import load_credentials, credentials_file_exists
from core.connection_worker import ConnectionController


class DashboardPage(BasePage):

    # Emesso quando la connessione ha successo, con il client e
    # l'istantanea del conto: la MainWindow si collega a questo segnale
    # per aggiornare la status bar globale.
    connection_established = Signal(object, object)  # (client, snapshot)
    connection_lost = Signal()

    def __init__(self, parent=None):
        super().__init__(
            title="Dashboard",
            subtitle="Panoramica generale del conto e delle posizioni attive.",
            parent=parent,
        )

        self._controller = None  # ConnectionController attivo, se presente

        self._build_connection_card()
        self._refresh_connection_state()

    # ------------------------------------------------------------------
    # Costruzione della card di stato connessione
    # ------------------------------------------------------------------
    def _build_connection_card(self):
        self._card = QFrame()
        self._card.setStyleSheet(f"""
            QFrame {{
                background-color: {COLORS['bg_elevated']};
                border: 1px solid {COLORS['border']};
                border-radius: 10px;
            }}
        """)

        card_layout = QVBoxLayout(self._card)
        card_layout.setContentsMargins(20, 18, 20, 18)
        card_layout.setSpacing(10)

        self._status_title = QLabel()
        self._status_title.setStyleSheet(f"""
            color: {COLORS['text_primary']};
            font-size: 15px;
            font-weight: 600;
        """)
        card_layout.addWidget(self._status_title)

        self._status_detail = QLabel()
        self._status_detail.setWordWrap(True)
        self._status_detail.setStyleSheet(f"""
            color: {COLORS['text_secondary']};
            font-size: 12.5px;
        """)
        card_layout.addWidget(self._status_detail)

        button_row = QHBoxLayout()
        button_row.setSpacing(10)

        self._action_btn = QPushButton()
        self._action_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._action_btn.setFixedHeight(36)
        self._action_btn.clicked.connect(self._on_action_button_clicked)
        button_row.addWidget(self._action_btn)
        button_row.addStretch(1)

        card_layout.addLayout(button_row)

        self.add_content_widget(self._card)

    # ------------------------------------------------------------------
    # Gestione degli stati: chiavi assenti / pronte / connesso / errore
    # ------------------------------------------------------------------
    def _refresh_connection_state(self):
        """Aggiorna il contenuto della card in base alla presenza o
        meno del file di configurazione. Chiamata all'avvio della
        pagina e dopo che l'utente salva nuove chiavi dal dialog."""
        if not credentials_file_exists():
            self._show_missing_keys_state()
        else:
            self._show_ready_to_connect_state()

    def _show_missing_keys_state(self):
        self._status_title.setText("Nessuna chiave API trovata")
        self._status_detail.setText(
            "Per collegare il tuo conto Binance, configura le chiavi API "
            "(permesso di lettura attivo, prelievo disattivato)."
        )
        self._action_btn.setText("Configura chiavi API")
        self._action_btn.setEnabled(True)
        self._action_btn.setStyleSheet(self._primary_button_stylesheet())
        self._action_btn.setProperty("action", "configure")

    def _show_ready_to_connect_state(self):
        self._status_title.setText("Chiavi API trovate")
        self._status_detail.setText(
            "Premi Connetti per collegarti al tuo conto Binance Spot."
        )
        self._action_btn.setText("Connetti")
        self._action_btn.setEnabled(True)
        self._action_btn.setStyleSheet(self._primary_button_stylesheet())
        self._action_btn.setProperty("action", "connect")

    def _show_connecting_state(self):
        self._status_title.setText("Connessione in corso...")
        self._status_detail.setText("Attendere, sto verificando le credenziali con Binance.")
        self._action_btn.setText("Connessione in corso...")
        self._action_btn.setEnabled(False)

    def _show_connected_state(self, snapshot):
        self._status_title.setText("Connesso a Binance")
        trading_note = (
            "Trading abilitato sulla chiave."
            if snapshot.can_trade
            else "Attenzione: il trading NON è abilitato su questa chiave (solo lettura)."
        )
        self._status_detail.setText(
            f"Saldo stablecoin (USDT/BUSD/USDC): {snapshot.total_balance_usdt:.2f}. "
            f"{trading_note}"
        )
        self._action_btn.setText("Riconnetti")
        self._action_btn.setEnabled(True)
        self._action_btn.setStyleSheet(self._secondary_button_stylesheet())
        self._action_btn.setProperty("action", "connect")

    def _show_error_state(self, message: str):
        self._status_title.setText("Connessione non riuscita")
        self._status_detail.setText(message)
        self._action_btn.setText("Riprova")
        self._action_btn.setEnabled(True)
        self._action_btn.setStyleSheet(self._primary_button_stylesheet())
        self._action_btn.setProperty("action", "connect")

    # ------------------------------------------------------------------
    # Azioni
    # ------------------------------------------------------------------
    def _on_action_button_clicked(self):
        action = self._action_btn.property("action")
        if action == "configure":
            self._open_api_keys_dialog()
        elif action == "connect":
            self._start_connection()

    def _open_api_keys_dialog(self):
        dialog = ApiKeysDialog(self)
        if dialog.exec():
            # L'utente ha salvato le chiavi: aggiorniamo lo stato e
            # avviamo subito un primo tentativo di connessione.
            self._refresh_connection_state()
            self._start_connection()

    def _start_connection(self):
        credentials = load_credentials()
        if credentials is None:
            # Il file potrebbe essere stato cancellato o corrotto dopo
            # l'ultimo controllo: ricontrolliamo lo stato della card.
            self._refresh_connection_state()
            return

        self._show_connecting_state()

        self._controller = ConnectionController(credentials, parent=self)
        self._controller.succeeded.connect(self._on_connection_succeeded)
        self._controller.failed.connect(self._on_connection_failed)
        self._controller.start()

    def _on_connection_succeeded(self, client, snapshot):
        self._show_connected_state(snapshot)
        self.connection_established.emit(client, snapshot)

    def _on_connection_failed(self, message: str):
        self._show_error_state(message)
        self.connection_lost.emit()

    # ------------------------------------------------------------------
    # Stili pulsanti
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
                padding: 6px 16px;
            }}
            QPushButton:hover {{
                background-color: {COLORS['bg_hover']};
                color: {COLORS['text_primary']};
            }}
        """
