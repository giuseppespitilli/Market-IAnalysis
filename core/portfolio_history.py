"""
portfolio_history.py
-----------------------
Registrazione e lettura dello storico del valore del portfolio nel
tempo.

Binance non offre un endpoint che restituisca "il valore storico del
portfolio nel tempo": l'unica strada concreta è costruircelo noi,
salvando un record ogni volta che il Portfolio viene aggiornato.
Questo significa che lo storico è disponibile solo da quando l'utente
inizia a usare questa funzionalità in avanti, non retroattivamente.

Usiamo SQLite (incluso nella libreria standard di Python, nessuna
nuova dipendenza) invece di un semplice file JSON: un JSON che
accumula un record ad ogni aggiornamento crescerebbe senza limiti e
andrebbe riletto e riscritto per intero ad ogni scrittura, mentre
SQLite gestisce inserimenti e interrogazioni in modo efficiente anche
con molte righe accumulate nel tempo.

File salvato in ~/.cryptotrader/portfolio_history.db (stessa cartella
delle altre configurazioni utente).
"""

import logging
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Optional

from core.config_manager import CONFIG_DIR

logger = logging.getLogger("cryptotrader.portfolio_history")

DB_FILE = CONFIG_DIR / "portfolio_history.db"


@dataclass
class PortfolioHistoryPoint:
    """Un singolo punto storico: quando è stato registrato e il valore
    totale del portfolio in quel momento, in USDT e in EUR."""
    timestamp: datetime
    total_value_usdt: float
    total_value_eur: float


def _get_connection() -> sqlite3.Connection:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(DB_FILE))
    connection.execute("""
        CREATE TABLE IF NOT EXISTS portfolio_snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp_utc TEXT NOT NULL,
            total_value_usdt REAL NOT NULL,
            total_value_eur REAL NOT NULL
        )
    """)
    return connection


def record_snapshot(total_value_usdt: float, total_value_eur: float) -> None:
    """
    Salva un nuovo punto storico con il timestamp corrente (UTC).

    Eventuali errori di scrittura vengono loggati ma non propagati:
    la registrazione dello storico è un effetto collaterale
    dell'aggiornamento del portfolio, non deve mai bloccare o far
    fallire la visualizzazione dei dati correnti se il salvataggio
    su disco avesse un problema (es. disco pieno, permessi).
    """
    try:
        connection = _get_connection()
        with connection:
            connection.execute(
                "INSERT INTO portfolio_snapshots (timestamp_utc, total_value_usdt, total_value_eur) "
                "VALUES (?, ?, ?)",
                (datetime.utcnow().isoformat(), total_value_usdt, total_value_eur),
            )
        connection.close()
    except sqlite3.Error as exc:
        logger.warning("Impossibile registrare lo snapshot storico del portfolio: %s", exc)


def load_history(days: Optional[int] = None) -> List[PortfolioHistoryPoint]:
    """
    Carica i punti storici registrati, ordinati dal più vecchio al più
    recente.

    days: se indicato, limita ai punti registrati negli ultimi N giorni.
        Se None, restituisce tutto lo storico disponibile.

    Restituisce una lista vuota (non solleva eccezioni) se il database
    non esiste ancora o in caso di errore di lettura: è il caso normale
    per un utente che non ha mai ancora aggiornato il Portfolio.
    """
    if not DB_FILE.is_file():
        return []

    try:
        connection = _get_connection()
        if days is not None:
            cutoff = (datetime.utcnow() - timedelta(days=days)).isoformat()
            cursor = connection.execute(
                "SELECT timestamp_utc, total_value_usdt, total_value_eur "
                "FROM portfolio_snapshots WHERE timestamp_utc >= ? ORDER BY timestamp_utc ASC",
                (cutoff,),
            )
        else:
            cursor = connection.execute(
                "SELECT timestamp_utc, total_value_usdt, total_value_eur "
                "FROM portfolio_snapshots ORDER BY timestamp_utc ASC"
            )

        rows = cursor.fetchall()
        connection.close()
    except sqlite3.Error as exc:
        logger.warning("Impossibile leggere lo storico del portfolio: %s", exc)
        return []

    points = []
    for timestamp_str, value_usdt, value_eur in rows:
        try:
            timestamp = datetime.fromisoformat(timestamp_str)
        except ValueError:
            continue
        points.append(PortfolioHistoryPoint(
            timestamp=timestamp,
            total_value_usdt=value_usdt,
            total_value_eur=value_eur,
        ))

    return points
