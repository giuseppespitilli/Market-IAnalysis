"""
preferences_manager.py
--------------------------
Preferenze applicative generiche che non rientrano né nelle chiavi API
(dato sensibile) né nella watchlist (lista dedicata con la sua logica).

Contiene: l'opzione "calcola variazione 1h sulla watchlist" e
l'interruttore generale "notifiche attive" (usato da
core.notification_service per decidere se inviare o no, indipendente
dalla configurazione del canale Telegram in sé). È pensata per
crescere con altre preferenze man mano che servono (es. modalità
notifica/automatica, percentuali di rischio globali).

Salvata come semplice JSON in ~/.cryptotrader/preferences.json.
"""

import json
import logging
from pathlib import Path
from typing import Any, Dict

from core.config_manager import CONFIG_DIR

logger = logging.getLogger("cryptotrader.preferences")

PREFERENCES_FILE = CONFIG_DIR / "preferences.json"

DEFAULT_PREFERENCES: Dict[str, Any] = {
    "enable_hourly_change": False,
    "notifications_enabled": False,
}


def load_preferences() -> Dict[str, Any]:
    """Carica le preferenze salvate, integrando con i default per
    qualunque chiave mancante (utile quando aggiungeremo nuove
    preferenze in futuro: i file vecchi continueranno a funzionare)."""
    preferences = dict(DEFAULT_PREFERENCES)

    if not PREFERENCES_FILE.is_file():
        return preferences

    try:
        with open(PREFERENCES_FILE, "r", encoding="utf-8") as f:
            saved = json.load(f)
        if isinstance(saved, dict):
            preferences.update(saved)
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("Preferenze non leggibili (%s), uso i default.", exc)

    return preferences


def save_preferences(preferences: Dict[str, Any]) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    with open(PREFERENCES_FILE, "w", encoding="utf-8") as f:
        json.dump(preferences, f, indent=2)


def set_preference(key: str, value: Any) -> None:
    """Utility comoda per aggiornare una singola preferenza senza dover
    ricaricare/risalvare manualmente l'intero dizionario dal chiamante."""
    preferences = load_preferences()
    preferences[key] = value
    save_preferences(preferences)
