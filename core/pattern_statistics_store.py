"""
pattern_statistics_store.py
-------------------------------
Persistenza dei risultati di valutazione dei pattern di candele
(core.pattern_backtester), organizzata per asset + timeframe + pattern
+ orizzonte temporale.

Lo scopo è costruire nel tempo una base di conoscenza su quali segnali
sono più affidabili, per quali asset, e su quali orizzonti — invece di
ripetere ogni volta l'analisi da zero e tenerla solo a video.

IMPORTANTE SULL'INTERPRETAZIONE: ogni record qui contiene anche
l'intervallo di confidenza (non solo la percentuale di successo
secca), proprio per evitare la trappola di trattare un risultato come
"verità consolidata" quando in realtà si basa su poche occorrenze e
potrebbe essere indistinguibile dal puro caso. Quando si confrontano
risultati tra asset/pattern diversi, guardare SEMPRE l'intervallo di
confidenza insieme al numero di occorrenze, non solo il valore centrale.

Salvato in ~/.cryptotrader/pattern_statistics.db (SQLite, stesso
pattern già usato per lo storico del portfolio).
"""

import logging
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import List, Optional

from core.config_manager import CONFIG_DIR
from core.pattern_backtester import PatternEvaluationResult

logger = logging.getLogger("cryptotrader.pattern_statistics_store")

DB_FILE = CONFIG_DIR / "pattern_statistics.db"


@dataclass
class StoredPatternStatistic:
    """Un record salvato: risultato di valutazione di un pattern, per
    un asset/timeframe/orizzonte specifico, con il timestamp di quando
    è stato calcolato (utile per sapere quanto è "fresco" rispetto ai
    dati più recenti disponibili)."""
    symbol: str
    timeframe: str
    pattern_key: str
    pattern_label: str
    direction: str
    horizon: int
    occurrences: int
    success_rate: Optional[float]
    success_rate_ci_lower: Optional[float]
    success_rate_ci_upper: Optional[float]
    average_return_pct: float
    volume_filter_description: str  # es. "nessuno", "volume>=1.5x", "volume<=1.0x"
    computed_at: Optional[datetime]


def _get_connection() -> sqlite3.Connection:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(DB_FILE))
    connection.execute("""
        CREATE TABLE IF NOT EXISTS pattern_statistics (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            symbol TEXT NOT NULL,
            timeframe TEXT NOT NULL,
            pattern_key TEXT NOT NULL,
            pattern_label TEXT NOT NULL,
            direction TEXT NOT NULL,
            horizon INTEGER NOT NULL,
            occurrences INTEGER NOT NULL,
            success_rate REAL,
            success_rate_ci_lower REAL,
            success_rate_ci_upper REAL,
            average_return_pct REAL NOT NULL,
            volume_filter_description TEXT NOT NULL,
            computed_at_utc TEXT NOT NULL,
            UNIQUE(symbol, timeframe, pattern_key, horizon, volume_filter_description)
        )
    """)
    return connection


def save_result(
    symbol: str,
    timeframe: str,
    result: PatternEvaluationResult,
    horizon: int,
    volume_filter_description: str = "nessuno",
) -> None:
    """
    Salva (o aggiorna, se esiste già un record per la stessa
    combinazione symbol+timeframe+pattern_key+horizon+filtro_volume)
    il risultato di una valutazione.

    L'aggiornamento (non un semplice accumulo di righe storiche) è
    intenzionale: vogliamo sempre l'ultima valutazione più recente per
    ogni combinazione, calcolata sui dati più aggiornati disponibili,
    non un accumulo di valutazioni progressivamente superate.
    """
    connection = _get_connection()
    with connection:
        connection.execute("""
            INSERT INTO pattern_statistics
                (symbol, timeframe, pattern_key, pattern_label, direction, horizon,
                 occurrences, success_rate, success_rate_ci_lower, success_rate_ci_upper,
                 average_return_pct, volume_filter_description, computed_at_utc)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(symbol, timeframe, pattern_key, horizon, volume_filter_description)
            DO UPDATE SET
                pattern_label = excluded.pattern_label,
                direction = excluded.direction,
                occurrences = excluded.occurrences,
                success_rate = excluded.success_rate,
                success_rate_ci_lower = excluded.success_rate_ci_lower,
                success_rate_ci_upper = excluded.success_rate_ci_upper,
                average_return_pct = excluded.average_return_pct,
                computed_at_utc = excluded.computed_at_utc
        """, (
            symbol, timeframe, result.pattern_key, result.pattern_label, result.direction, horizon,
            result.occurrences, result.success_rate, result.success_rate_ci_lower, result.success_rate_ci_upper,
            result.average_return_pct, volume_filter_description,
            datetime.now(timezone.utc).isoformat(),
        ))
    connection.close()


def save_results(
    symbol: str,
    timeframe: str,
    results: List[PatternEvaluationResult],
    horizon: int,
    volume_filter_description: str = "nessuno",
) -> None:
    """Salva una lista di risultati (es. l'output di evaluate_all_patterns)
    in un'unica chiamata, per comodità del chiamante."""
    for result in results:
        save_result(symbol, timeframe, result, horizon, volume_filter_description)


def load_all_statistics(
    symbol: Optional[str] = None,
    pattern_key: Optional[str] = None,
) -> List[StoredPatternStatistic]:
    """
    Carica le statistiche salvate, opzionalmente filtrate per asset
    e/o pattern. Senza filtri, restituisce tutto quello che è stato
    salvato finora (utile per una vista d'insieme comparativa tra
    asset/pattern/orizzonti diversi).
    """
    if not DB_FILE.is_file():
        return []

    try:
        connection = _get_connection()
        query = """
            SELECT symbol, timeframe, pattern_key, pattern_label, direction, horizon,
                   occurrences, success_rate, success_rate_ci_lower, success_rate_ci_upper,
                   average_return_pct, volume_filter_description, computed_at_utc
            FROM pattern_statistics
            WHERE 1=1
        """
        params = []
        if symbol is not None:
            query += " AND symbol = ?"
            params.append(symbol)
        if pattern_key is not None:
            query += " AND pattern_key = ?"
            params.append(pattern_key)
        query += " ORDER BY symbol, pattern_key, horizon"

        cursor = connection.execute(query, params)
        rows = cursor.fetchall()
        connection.close()
    except sqlite3.Error as exc:
        logger.warning("Impossibile leggere le statistiche pattern salvate: %s", exc)
        return []

    results = []
    for row in rows:
        (symbol_, timeframe_, pattern_key_, pattern_label_, direction_, horizon_,
         occurrences_, success_rate_, ci_lower_, ci_upper_,
         avg_return_, volume_filter_, computed_at_str) = row

        try:
            computed_at = datetime.fromisoformat(computed_at_str)
        except (ValueError, TypeError):
            computed_at = None

        results.append(StoredPatternStatistic(
            symbol=symbol_,
            timeframe=timeframe_,
            pattern_key=pattern_key_,
            pattern_label=pattern_label_,
            direction=direction_,
            horizon=horizon_,
            occurrences=occurrences_,
            success_rate=success_rate_,
            success_rate_ci_lower=ci_lower_,
            success_rate_ci_upper=ci_upper_,
            average_return_pct=avg_return_,
            volume_filter_description=volume_filter_,
            computed_at=computed_at,
        ))

    return results
