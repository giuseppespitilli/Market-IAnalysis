"""
telegram_notifier.py
-----------------------
Invio di notifiche tramite Telegram Bot API.

Usiamo solo la libreria standard di Python (urllib), senza aggiungere
una dipendenza come `requests`: l'API di Telegram è un semplice
endpoint REST e una richiesta POST con urllib è del tutto sufficiente
per il nostro caso d'uso (inviare messaggi di testo).

Come ottenere le credenziali necessarie (bot_token, chat_id):
  1. Su Telegram, cerca @BotFather e manda /newbot
  2. BotFather restituisce un token nel formato "123456789:ABCdef..."
  3. Apri una chat con il bot appena creato e mandagli un messaggio
     qualsiasi (necessario: un bot non può scrivere per primo)
  4. Usa fetch_latest_chat_id() di questo modulo per recuperare
     automaticamente il chat_id dall'ultimo messaggio inviato al bot,
     invece di doverlo cercare manualmente
"""

import json
import logging
import urllib.request
import urllib.parse
import urllib.error
from dataclasses import dataclass
from typing import Optional

logger = logging.getLogger("cryptotrader.telegram")

TELEGRAM_API_BASE = "https://api.telegram.org/bot"
REQUEST_TIMEOUT_SECONDS = 10


@dataclass
class TelegramSendResult:
    """Esito di un tentativo di invio notifica, pensato per essere
    mostrato direttamente nella UI: success=True/False più un
    messaggio descrittivo, mai un'eccezione propagata al chiamante."""
    success: bool
    message: str


def send_message(bot_token: str, chat_id: str, text: str) -> TelegramSendResult:
    """
    Invia un messaggio di testo tramite il bot Telegram indicato.

    Non solleva eccezioni: qualunque problema (token non valido, chat_id
    sbagliato, nessuna connessione internet, timeout) viene intercettato
    e restituito come TelegramSendResult(success=False, message=...),
    in modo che la UI possa sempre mostrare un messaggio comprensibile
    senza dover gestire eccezioni di rete a ogni chiamata.
    """
    if not bot_token or not chat_id:
        return TelegramSendResult(
            success=False,
            message="Token del bot o chat_id mancanti.",
        )

    url = f"{TELEGRAM_API_BASE}{bot_token}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": text,
    }

    try:
        data = urllib.parse.urlencode(payload).encode("utf-8")
        request = urllib.request.Request(url, data=data, method="POST")

        with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
            response_body = json.loads(response.read().decode("utf-8"))

        if response_body.get("ok"):
            return TelegramSendResult(success=True, message="Notifica inviata con successo.")

        # Telegram risponde comunque con HTTP 200 in alcuni casi di
        # errore applicativo, segnalando il problema nel campo
        # "description" del corpo della risposta.
        description = response_body.get("description", "Errore non specificato da Telegram.")
        return TelegramSendResult(success=False, message=f"Telegram ha rifiutato il messaggio: {description}")

    except urllib.error.HTTPError as exc:
        try:
            error_body = json.loads(exc.read().decode("utf-8"))
            description = error_body.get("description", str(exc))
        except (json.JSONDecodeError, UnicodeDecodeError, AttributeError):
            description = str(exc)
        logger.warning("Errore HTTP da Telegram: %s", description)
        return TelegramSendResult(success=False, message=f"Errore da Telegram: {description}")

    except urllib.error.URLError as exc:
        logger.warning("Errore di rete verso Telegram: %s", exc)
        return TelegramSendResult(
            success=False,
            message="Impossibile contattare Telegram. Verifica la connessione internet.",
        )

    except Exception as exc:
        logger.exception("Errore imprevisto nell'invio della notifica Telegram")
        return TelegramSendResult(
            success=False,
            message=f"Errore imprevisto: {type(exc).__name__} — {exc}",
        )


@dataclass
class ChatIdLookupResult:
    """Esito del tentativo di recuperare automaticamente il chat_id
    dall'ultimo messaggio inviato al bot."""
    success: bool
    chat_id: Optional[str]
    message: str


def fetch_latest_chat_id(bot_token: str) -> ChatIdLookupResult:
    """
    Recupera il chat_id dell'ultimo utente che ha scritto al bot,
    leggendo gli aggiornamenti recenti tramite l'endpoint getUpdates.

    Usato dalla UI per evitare che l'utente debba cercare manualmente
    il proprio chat_id: gli basta scrivere un messaggio qualsiasi al
    bot e poi premere "Recupera chat_id" nelle Impostazioni.

    Restituisce success=False con un messaggio chiaro se non ci sono
    aggiornamenti recenti (es. l'utente non ha ancora scritto al bot),
    se il token non è valido, o in caso di problemi di rete.
    """
    if not bot_token:
        return ChatIdLookupResult(success=False, chat_id=None, message="Token del bot mancante.")

    url = f"{TELEGRAM_API_BASE}{bot_token}/getUpdates"

    try:
        with urllib.request.urlopen(url, timeout=REQUEST_TIMEOUT_SECONDS) as response:
            response_body = json.loads(response.read().decode("utf-8"))

        if not response_body.get("ok"):
            description = response_body.get("description", "Errore non specificato da Telegram.")
            return ChatIdLookupResult(success=False, chat_id=None, message=f"Telegram ha risposto con un errore: {description}")

        results = response_body.get("result", [])
        if not results:
            return ChatIdLookupResult(
                success=False,
                chat_id=None,
                message=(
                    "Nessun messaggio trovato. Apri una chat con il tuo bot su "
                    "Telegram, mandagli un messaggio qualsiasi, poi riprova."
                ),
            )

        # Prendiamo l'aggiornamento più recente: è il messaggio più
        # probabile da cui estrarre il chat_id dell'utente che ha
        # appena scritto al bot.
        latest_update = results[-1]
        message = latest_update.get("message", {})
        chat = message.get("chat", {})
        chat_id = chat.get("id")

        if chat_id is None:
            return ChatIdLookupResult(
                success=False,
                chat_id=None,
                message="Impossibile determinare il chat_id dall'ultimo messaggio.",
            )

        return ChatIdLookupResult(success=True, chat_id=str(chat_id), message="Chat ID recuperato con successo.")

    except urllib.error.HTTPError as exc:
        try:
            error_body = json.loads(exc.read().decode("utf-8"))
            description = error_body.get("description", str(exc))
        except (json.JSONDecodeError, UnicodeDecodeError, AttributeError):
            description = str(exc)
        logger.warning("Errore HTTP da Telegram durante getUpdates: %s", description)
        return ChatIdLookupResult(success=False, chat_id=None, message=f"Errore da Telegram: {description}")

    except urllib.error.URLError as exc:
        logger.warning("Errore di rete verso Telegram durante getUpdates: %s", exc)
        return ChatIdLookupResult(
            success=False,
            chat_id=None,
            message="Impossibile contattare Telegram. Verifica la connessione internet.",
        )

    except Exception as exc:
        logger.exception("Errore imprevisto nel recupero del chat_id")
        return ChatIdLookupResult(
            success=False,
            chat_id=None,
            message=f"Errore imprevisto: {type(exc).__name__} — {exc}",
        )
