"""
config_manager.py
-------------------
Gestione sicura delle credenziali sensibili dell'applicazione: chiavi
API di Binance e credenziali del bot Telegram usato per le notifiche.

PRINCIPIO DI SICUREZZA IMPORTANTE:
Le credenziali non vengono MAI salvate dentro la cartella del progetto.
Vengono invece salvate in un file nella cartella home dell'utente
(~/.cryptotrader/config.env), per i seguenti motivi:

  - Il progetto potrebbe in futuro essere versionato con git, copiato,
    condiviso, sincronizzato su cloud: tenere le credenziali fuori da
    questa cartella riduce drasticamente il rischio di fuga accidentale.
  - Su Linux/Mac il file viene creato con permessi 600 (leggibile e
    scrivibile solo dal proprietario), così altri utenti del sistema
    non possono leggerlo.

Il file usa un formato semplice "CHIAVE=valore" (una per riga),
non un formato eseguibile, per evitare di introdurre codice arbitrario
in fase di lettura. Le credenziali Binance e quelle Telegram condividono
lo stesso file (righe diverse), così l'utente ha un solo posto da
proteggere e una sola cartella di configurazione da conoscere.
"""

import os
import stat
from pathlib import Path
from typing import Optional, NamedTuple, Dict


CONFIG_DIR = Path.home() / ".cryptotrader"
CONFIG_FILE = CONFIG_DIR / "config.env"

API_KEY_FIELD = "BINANCE_API_KEY"
API_SECRET_FIELD = "BINANCE_API_SECRET"

TELEGRAM_TOKEN_FIELD = "TELEGRAM_BOT_TOKEN"
TELEGRAM_CHAT_ID_FIELD = "TELEGRAM_CHAT_ID"


class ApiCredentials(NamedTuple):
    api_key: str
    api_secret: str


class TelegramCredentials(NamedTuple):
    bot_token: str
    chat_id: str


def credentials_file_exists() -> bool:
    """Controlla se il file di configurazione esiste già."""
    return CONFIG_FILE.is_file()


def _read_all_fields() -> Dict[str, str]:
    """
    Legge tutte le righe "CHIAVE=valore" dal file di configurazione,
    indipendentemente da quali credenziali rappresentano (Binance,
    Telegram, o altre che si aggiungeranno in futuro).

    Restituisce un dizionario vuoto se il file non esiste o non è
    leggibile, senza sollevare eccezioni: ogni funzione di lettura
    specifica (load_credentials, load_telegram_credentials) decide poi
    come comportarsi in base ai campi effettivamente presenti.
    """
    if not credentials_file_exists():
        return {}

    values = {}
    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, value = line.partition("=")
                values[key.strip()] = value.strip()
    except OSError:
        return {}

    return values


def _write_all_fields(values: Dict[str, str]) -> None:
    """
    Scrive tutti i campi indicati nel file di configurazione, in un
    formato leggibile, e applica i permessi restrittivi. Sovrascrive
    l'intero file: il chiamante deve quindi unire i campi esistenti
    con quelli nuovi PRIMA di chiamare questa funzione (vedi
    save_credentials e save_telegram_credentials, che fanno esattamente
    questo), altrimenti salvare solo le credenziali Telegram
    cancellerebbe quelle Binance già presenti, e viceversa.
    """
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)

    lines = [
        "# File di configurazione CryptoTrader.",
        "# Contiene credenziali sensibili (chiavi API Binance, bot Telegram):",
        "# NON condividere questo file e NON copiarlo dentro la cartella",
        "# del progetto o un repository.",
    ]
    for key, value in values.items():
        lines.append(f"{key}={value}")

    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    # Permessi restrittivi: solo il proprietario può leggere/scrivere.
    # Su Windows questa chiamata non ha effetto (il modello permessi è
    # diverso), ma non causa errori.
    try:
        os.chmod(CONFIG_FILE, stat.S_IRUSR | stat.S_IWUSR)
    except OSError:
        pass


# ---------------------------------------------------------------------------
# Credenziali Binance
# ---------------------------------------------------------------------------

def load_credentials() -> Optional[ApiCredentials]:
    """
    Legge le credenziali Binance dal file di configurazione.

    Restituisce None se il file non esiste o se è malformato
    (mancano una o entrambe le chiavi richieste), così il chiamante
    può distinguere facilmente "file assente" da "file corrotto"
    e mostrare il messaggio appropriato nella UI.
    """
    values = _read_all_fields()

    api_key = values.get(API_KEY_FIELD, "")
    api_secret = values.get(API_SECRET_FIELD, "")

    if not api_key or not api_secret:
        return None

    return ApiCredentials(api_key=api_key, api_secret=api_secret)


def save_credentials(api_key: str, api_secret: str) -> None:
    """
    Salva le credenziali Binance nel file di configurazione, creando
    la cartella se non esiste. Preserva eventuali credenziali Telegram
    già presenti nello stesso file (vedi _write_all_fields).
    """
    values = _read_all_fields()
    values[API_KEY_FIELD] = api_key.strip()
    values[API_SECRET_FIELD] = api_secret.strip()
    _write_all_fields(values)


def delete_credentials() -> None:
    """Rimuove le sole credenziali Binance dal file di configurazione,
    preservando eventuali credenziali Telegram già presenti. Se dopo
    la rimozione il file non contiene più alcun campo, viene eliminato
    del tutto (nessun file vuoto lasciato sul disco)."""
    values = _read_all_fields()
    values.pop(API_KEY_FIELD, None)
    values.pop(API_SECRET_FIELD, None)

    if values:
        _write_all_fields(values)
    else:
        try:
            CONFIG_FILE.unlink(missing_ok=True)
        except OSError:
            pass


# ---------------------------------------------------------------------------
# Credenziali Telegram
# ---------------------------------------------------------------------------

def telegram_credentials_exist() -> bool:
    """Controlla se sono presenti sia il token del bot sia il chat_id:
    entrambi sono necessari per poter inviare notifiche."""
    values = _read_all_fields()
    return bool(values.get(TELEGRAM_TOKEN_FIELD)) and bool(values.get(TELEGRAM_CHAT_ID_FIELD))


def load_telegram_credentials() -> Optional[TelegramCredentials]:
    """Legge le credenziali del bot Telegram. Restituisce None se
    mancano (in tutto o in parte), così il chiamante può distinguere
    'non configurato' da 'configurato correttamente'."""
    values = _read_all_fields()

    bot_token = values.get(TELEGRAM_TOKEN_FIELD, "")
    chat_id = values.get(TELEGRAM_CHAT_ID_FIELD, "")

    if not bot_token or not chat_id:
        return None

    return TelegramCredentials(bot_token=bot_token, chat_id=chat_id)


def save_telegram_credentials(bot_token: str, chat_id: str) -> None:
    """Salva le credenziali del bot Telegram, preservando eventuali
    credenziali Binance già presenti nello stesso file."""
    values = _read_all_fields()
    values[TELEGRAM_TOKEN_FIELD] = bot_token.strip()
    values[TELEGRAM_CHAT_ID_FIELD] = chat_id.strip()
    _write_all_fields(values)


def delete_telegram_credentials() -> None:
    """Rimuove le sole credenziali Telegram, preservando eventuali
    credenziali Binance già presenti."""
    values = _read_all_fields()
    values.pop(TELEGRAM_TOKEN_FIELD, None)
    values.pop(TELEGRAM_CHAT_ID_FIELD, None)

    if values:
        _write_all_fields(values)
    else:
        try:
            CONFIG_FILE.unlink(missing_ok=True)
        except OSError:
            pass
