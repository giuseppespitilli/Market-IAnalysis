"""
notification_service.py
---------------------------
Punto unico per inviare notifiche dall'applicazione, indipendentemente
da dove nel codice viene generato l'evento da notificare (oggi: solo
il pulsante di test nelle Impostazioni; in futuro: il motore di
strategie per i segnali di buy/sell).

Centralizzare qui i controlli (interruttore generale attivo? canale
configurato?) evita di doverli ripetere ad ogni punto del codice che
vorrà inviare una notifica, e garantisce un comportamento coerente:
se l'utente disattiva le notifiche dalle Impostazioni, NESSUN punto
del programma invierà più nulla, senza bisogno di modificare altri
file.
"""

import logging
from dataclasses import dataclass

from core.config_manager import load_telegram_credentials
from core.preferences_manager import load_preferences
from core.telegram_notifier import send_message, TelegramSendResult

logger = logging.getLogger("cryptotrader.notification_service")


@dataclass
class NotificationResult:
    """Esito di un tentativo di notifica attraverso il servizio
    generale: distingue il caso 'non inviata perché disattivata o non
    configurata' da un vero fallimento di invio, così la UI può
    mostrare messaggi diversi nei due casi."""
    attempted: bool  # True se si è davvero tentato un invio
    success: bool
    message: str


def send_notification(text: str) -> NotificationResult:
    """
    Invia una notifica testuale, rispettando l'interruttore generale
    "notifiche attive" e la presenza di credenziali Telegram valide.

    Restituisce sempre un NotificationResult, mai un'eccezione: questa
    funzione è pensata per essere chiamata anche da codice che non
    deve mai bloccarsi per un problema di notifica (es. un futuro
    motore di trading non deve fermarsi se Telegram non risponde).
    """
    preferences = load_preferences()
    notifications_enabled = bool(preferences.get("notifications_enabled", False))

    if not notifications_enabled:
        return NotificationResult(
            attempted=False,
            success=False,
            message="Le notifiche sono disattivate nelle Impostazioni.",
        )

    credentials = load_telegram_credentials()
    if credentials is None:
        return NotificationResult(
            attempted=False,
            success=False,
            message="Bot Telegram non configurato. Configuralo nelle Impostazioni.",
        )

    result: TelegramSendResult = send_message(credentials.bot_token, credentials.chat_id, text)

    if not result.success:
        logger.warning("Invio notifica fallito: %s", result.message)

    return NotificationResult(
        attempted=True,
        success=result.success,
        message=result.message,
    )
