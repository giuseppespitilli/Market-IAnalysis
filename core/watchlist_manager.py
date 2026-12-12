"""
watchlist_manager.py
-----------------------
Gestione della lista di coppie di trading "preferite" (watchlist)
mostrate nella pagina Mercati: caricamento all'avvio e salvataggio
dopo ogni modifica.

A differenza delle chiavi API, la watchlist non è un dato sensibile:
viene comunque salvata nella stessa cartella ~/.cryptotrader/ per
tenere insieme tutti i dati personali dell'app (non nella cartella
del progetto, per coerenza con l'approccio già adottato e perché è
comunque preferenza dell'utente, non un asset del software).
"""

import json
from typing import List

from core.config_manager import CONFIG_DIR

WATCHLIST_FILE = CONFIG_DIR / "watchlist.json"

DEFAULT_WATCHLIST = ["BTCUSDT", "ETHUSDT", "BNBUSDT", "SOLUSDT"]


def load_watchlist() -> List[str]:
    """
    Carica la watchlist salvata. Se il file non esiste o è corrotto,
    restituisce una watchlist predefinita ragionevole, così la pagina
    Mercati ha sempre qualcosa da mostrare anche al primo avvio.
    """
    if not WATCHLIST_FILE.is_file():
        return list(DEFAULT_WATCHLIST)

    try:
        with open(WATCHLIST_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        symbols = data.get("symbols", [])
        if isinstance(symbols, list) and all(isinstance(s, str) for s in symbols):
            # Normalizza in maiuscolo e rimuove duplicati mantenendo l'ordine.
            seen = set()
            normalized = []
            for s in symbols:
                upper = s.strip().upper()
                if upper and upper not in seen:
                    seen.add(upper)
                    normalized.append(upper)
            return normalized if normalized else list(DEFAULT_WATCHLIST)
    except (OSError, json.JSONDecodeError, AttributeError):
        pass

    return list(DEFAULT_WATCHLIST)


def save_watchlist(symbols: List[str]) -> None:
    """Salva la watchlist su file, creando la cartella se necessario."""
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)

    seen = set()
    normalized = []
    for s in symbols:
        upper = s.strip().upper()
        if upper and upper not in seen:
            seen.add(upper)
            normalized.append(upper)

    with open(WATCHLIST_FILE, "w", encoding="utf-8") as f:
        json.dump({"symbols": normalized}, f, indent=2)
