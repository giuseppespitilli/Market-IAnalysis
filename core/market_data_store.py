"""
market_data_store.py
-----------------------
Gestione dello storage locale dei dati storici di mercato (candele
OHLCV), organizzato così:

  ~/.cryptotrader/market_data/
      BTCUSDT_1h.parquet      <- dati grezzi, uno per asset+timeframe
      BTCUSDT_1d.parquet
      ETHUSDT_1h.parquet
      ...
      _index.db               <- indice SQLite con lo stato di ogni file

Perché Parquet: formato colonnare compresso, lettura/scrittura molto
più rapida di CSV per serie numeriche di queste dimensioni, e nessuna
ambiguità di parsing (i tipi sono salvati nel file stesso).

Perché un indice SQLite separato: Parquet non è un formato testuale
"apribile a colpo d'occhio" per leggere subito il range di date di un
file. Per mostrare in UI una tabella di stato (centinaia di righe,
una per asset+timeframe) senza dover apri ogni singolo file Parquet
solo per leggere prima/ultima candela, teniamo un indice leggero e
veloce da consultare, aggiornato ad ogni scrittura.

Ogni candela è identificata dal suo open_time (timestamp di apertura,
in millisecondi, lo stesso formato usato da Binance): è la chiave
naturale per deduplicare e per il merge incrementale dei nuovi dati.
"""

import logging
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

import pandas as pd

from core.config_manager import CONFIG_DIR

logger = logging.getLogger("cryptotrader.market_data_store")

MARKET_DATA_DIR = CONFIG_DIR / "market_data"
INDEX_DB_FILE = MARKET_DATA_DIR / "_index.db"

# Colonne attese in ogni Parquet, nello stesso ordine restituito da
# Binance per le klines (vedi core.market_data_client.Candle).
CANDLE_COLUMNS = ["open_time_ms", "open", "high", "low", "close", "volume"]


@dataclass
class DatasetInfo:
    """Stato di un singolo dataset asset+timeframe, come mostrato
    nella pagina Dati di Mercato."""
    symbol: str
    timeframe: str
    candle_count: int
    first_open_time: Optional[datetime]  # None se il dataset è vuoto/assente
    last_open_time: Optional[datetime]
    last_updated: Optional[datetime]  # quando abbiamo scritto l'ultima volta questo file


def _file_path(symbol: str, timeframe: str) -> Path:
    return MARKET_DATA_DIR / f"{symbol}_{timeframe}.parquet"


def _get_index_connection() -> sqlite3.Connection:
    MARKET_DATA_DIR.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(INDEX_DB_FILE))
    connection.execute("""
        CREATE TABLE IF NOT EXISTS dataset_index (
            symbol TEXT NOT NULL,
            timeframe TEXT NOT NULL,
            candle_count INTEGER NOT NULL,
            first_open_time_ms INTEGER,
            last_open_time_ms INTEGER,
            last_updated_utc TEXT NOT NULL,
            PRIMARY KEY (symbol, timeframe)
        )
    """)
    return connection


def _update_index(symbol: str, timeframe: str, candle_count: int,
                   first_open_time_ms: Optional[int], last_open_time_ms: Optional[int]) -> None:
    connection = _get_index_connection()
    with connection:
        connection.execute("""
            INSERT INTO dataset_index
                (symbol, timeframe, candle_count, first_open_time_ms, last_open_time_ms, last_updated_utc)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(symbol, timeframe) DO UPDATE SET
                candle_count = excluded.candle_count,
                first_open_time_ms = excluded.first_open_time_ms,
                last_open_time_ms = excluded.last_open_time_ms,
                last_updated_utc = excluded.last_updated_utc
        """, (
            symbol, timeframe, candle_count, first_open_time_ms, last_open_time_ms,
            datetime.now(timezone.utc).isoformat(),
        ))
    connection.close()


def _ms_to_datetime(ms: Optional[int]) -> Optional[datetime]:
    if ms is None:
        return None
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc)


def list_dataset_info(symbols: Optional[List[str]] = None) -> List[DatasetInfo]:
    """
    Restituisce lo stato di tutti i dataset noti all'indice (o solo
    quelli per i simboli indicati, se specificati), per popolare la
    tabella di stato nella pagina Dati di Mercato.

    Legge SOLO l'indice SQLite, non i file Parquet: è la consultazione
    rapida pensata per l'uso da UI, anche con centinaia di combinazioni
    asset+timeframe.
    """
    if not INDEX_DB_FILE.is_file():
        return []

    try:
        connection = _get_index_connection()
        if symbols:
            placeholders = ",".join("?" for _ in symbols)
            cursor = connection.execute(
                f"SELECT symbol, timeframe, candle_count, first_open_time_ms, "
                f"last_open_time_ms, last_updated_utc FROM dataset_index "
                f"WHERE symbol IN ({placeholders}) ORDER BY symbol, timeframe",
                symbols,
            )
        else:
            cursor = connection.execute(
                "SELECT symbol, timeframe, candle_count, first_open_time_ms, "
                "last_open_time_ms, last_updated_utc FROM dataset_index "
                "ORDER BY symbol, timeframe"
            )
        rows = cursor.fetchall()
        connection.close()
    except sqlite3.Error as exc:
        logger.warning("Impossibile leggere l'indice dei dati di mercato: %s", exc)
        return []

    results = []
    for symbol, timeframe, candle_count, first_ms, last_ms, last_updated_str in rows:
        try:
            last_updated = datetime.fromisoformat(last_updated_str)
        except (ValueError, TypeError):
            last_updated = None

        results.append(DatasetInfo(
            symbol=symbol,
            timeframe=timeframe,
            candle_count=candle_count,
            first_open_time=_ms_to_datetime(first_ms),
            last_open_time=_ms_to_datetime(last_ms),
            last_updated=last_updated,
        ))

    return results


def load_candles_df(symbol: str, timeframe: str) -> Optional[pd.DataFrame]:
    """
    Carica il DataFrame delle candele salvate per asset+timeframe, o
    None se il file non esiste ancora. Le colonne sono quelle in
    CANDLE_COLUMNS, ordinate per open_time_ms crescente.
    """
    path = _file_path(symbol, timeframe)
    if not path.is_file():
        return None

    try:
        return pd.read_parquet(path)
    except Exception as exc:
        logger.warning("Impossibile leggere %s: %s", path, exc)
        return None


def save_candles_df(symbol: str, timeframe: str, df: pd.DataFrame) -> None:
    """
    Salva (sovrascrivendo) il DataFrame delle candele per asset+timeframe
    e aggiorna l'indice. Il chiamante è responsabile di aver già unito
    eventuali dati precedenti con i nuovi (vedi
    historical_data_downloader.merge_and_deduplicate), così questa
    funzione si limita a scrivere lo stato finale, senza ambiguità su
    cosa venga sovrascritto.
    """
    MARKET_DATA_DIR.mkdir(parents=True, exist_ok=True)
    path = _file_path(symbol, timeframe)

    df = df.sort_values("open_time_ms").reset_index(drop=True)
    df.to_parquet(path, index=False)

    candle_count = len(df)
    first_open_time_ms = int(df["open_time_ms"].iloc[0]) if candle_count > 0 else None
    last_open_time_ms = int(df["open_time_ms"].iloc[-1]) if candle_count > 0 else None

    _update_index(symbol, timeframe, candle_count, first_open_time_ms, last_open_time_ms)


def dataset_exists(symbol: str, timeframe: str) -> bool:
    return _file_path(symbol, timeframe).is_file()


def delete_dataset(symbol: str, timeframe: str) -> None:
    """Elimina il file Parquet e la relativa riga nell'indice, se
    presenti (utile per un futuro pulsante 'Rimuovi dataset' in UI)."""
    path = _file_path(symbol, timeframe)
    try:
        path.unlink(missing_ok=True)
    except OSError as exc:
        logger.warning("Impossibile eliminare %s: %s", path, exc)

    try:
        connection = _get_index_connection()
        with connection:
            connection.execute(
                "DELETE FROM dataset_index WHERE symbol = ? AND timeframe = ?",
                (symbol, timeframe),
            )
        connection.close()
    except sqlite3.Error as exc:
        logger.warning("Impossibile aggiornare l'indice dopo l'eliminazione: %s", exc)
