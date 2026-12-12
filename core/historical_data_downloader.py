"""
historical_data_downloader.py
---------------------------------
Logica di alto livello per scaricare e mantenere aggiornati i dataset
storici di candele, per ogni combinazione asset+timeframe.

Due modalità, entrambe gestite dalla stessa funzione `download_dataset`:

  - Download iniziale: nessun dato presente su disco, si scarica da
    `start_time_ms` (calcolato in base al periodo di default per quel
    timeframe, vedi DEFAULT_HISTORY_BY_TIMEFRAME) fino ad ora.
  - Aggiornamento incrementale: dati già presenti, si scarica solo da
    dopo l'ultima candela già salvata, e si uniscono i nuovi dati a
    quelli esistenti (deduplicando per open_time_ms, nel caso Binance
    restituisca di nuovo l'ultima candela già posseduta).

In entrambi i casi il risultato finale viene scritto con
market_data_store.save_candles_df, che aggiorna anche l'indice usato
dalla pagina "Dati di Mercato" per mostrare lo stato.
"""

import logging
from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
from typing import List, Optional

import pandas as pd

from core.market_data_client import MarketDataClient, MarketDataError, Candle
from core import market_data_store as store

logger = logging.getLogger("cryptotrader.historical_downloader")


# Periodo di storico scaricato di default al primo download, per
# timeframe. Sono solo i DEFAULT: la pagina "Dati di Mercato" permette
# di richiedere esplicitamente un periodo diverso per un download
# manuale, questi valori si usano quando non viene specificato altro.
DEFAULT_HISTORY_BY_TIMEFRAME = {
    "1m": timedelta(days=60),       # ultimi 2 mesi
    "15m": timedelta(days=182),     # ultimi 6 mesi
    "1h": timedelta(days=730),      # ultimi 2 anni
    "4h": timedelta(days=1460),     # ultimi 4 anni
    "1d": None,                     # tutto lo storico disponibile
}

# Data oltre la quale è certo che Binance non abbia dati (il suo
# lancio è del 2017): usata come "inizio assoluto" quando si richiede
# "tutto lo storico disponibile" per il timeframe 1d.
BINANCE_LAUNCH_DATE = datetime(2017, 1, 1, tzinfo=timezone.utc)

SUPPORTED_TIMEFRAMES = ["1m", "15m", "1h", "4h", "1d"]


@dataclass
class DownloadResult:
    symbol: str
    timeframe: str
    success: bool
    new_candle_count: int  # quante candele NUOVE sono state aggiunte in questo download
    total_candle_count: int  # totale candele nel dataset dopo il download
    message: str


def _default_start_time_ms(timeframe: str) -> int:
    history = DEFAULT_HISTORY_BY_TIMEFRAME.get(timeframe)
    if history is None:
        start_dt = BINANCE_LAUNCH_DATE
    else:
        start_dt = datetime.now(timezone.utc) - history
    return int(start_dt.timestamp() * 1000)


def _candles_to_df(candles: List[Candle]) -> pd.DataFrame:
    return pd.DataFrame([
        {
            "open_time_ms": c.open_time_ms,
            "open": c.open,
            "high": c.high,
            "low": c.low,
            "close": c.close,
            "volume": c.volume,
        }
        for c in candles
    ], columns=store.CANDLE_COLUMNS)


def merge_and_deduplicate(existing_df: Optional[pd.DataFrame], new_df: pd.DataFrame) -> pd.DataFrame:
    """
    Unisce il DataFrame esistente con quello nuovo, rimuovendo eventuali
    duplicati per open_time_ms (può succedere che l'ultima candela
    già posseduta venga richiesta di nuovo, se era ancora "in corso"
    al momento del download precedente e quindi i suoi valori
    high/low/close fossero da aggiornare) e mantenendo, in caso di
    duplicato, la versione più RECENTE (quella nuova): una candela
    ottenuta di nuovo da Binance riflette dati più completi/definitivi
    di quella salvata in precedenza, se quella candela non era ancora
    chiusa al momento del download precedente.
    """
    if existing_df is None or existing_df.empty:
        combined = new_df
    else:
        combined = pd.concat([existing_df, new_df], ignore_index=True)

    if combined.empty:
        return combined

    # keep="last": tra righe con lo stesso open_time_ms, mantiene quella
    # che appare più avanti nella concatenazione, cioè quella del
    # DataFrame nuovo (new_df è sempre concatenato dopo existing_df).
    combined = combined.drop_duplicates(subset="open_time_ms", keep="last")
    combined = combined.sort_values("open_time_ms").reset_index(drop=True)

    return combined


def download_dataset(
    client: MarketDataClient,
    symbol: str,
    timeframe: str,
    start_time_ms: Optional[int] = None,
    progress_callback=None,
) -> DownloadResult:
    """
    Scarica (download iniziale) o aggiorna (incrementale) il dataset
    per symbol+timeframe.

    start_time_ms: se indicato, forza l'inizio del download (utile per
        un download iniziale con un periodo scelto esplicitamente
        dall'utente). Se None:
          - se il dataset esiste già, si riparte da dopo l'ultima
            candela posseduta (aggiornamento incrementale)
          - se non esiste, si usa il periodo di default per quel
            timeframe (vedi DEFAULT_HISTORY_BY_TIMEFRAME)

    Non solleva eccezioni: eventuali errori (di rete, di formato dati)
    vengono restituiti come DownloadResult(success=False, message=...),
    pensato per essere mostrato direttamente nella riga della tabella
    di stato relativa a questo asset+timeframe, senza interrompere il
    download delle altre combinazioni asset+timeframe in corso.
    """
    if timeframe not in SUPPORTED_TIMEFRAMES:
        return DownloadResult(
            symbol=symbol, timeframe=timeframe, success=False,
            new_candle_count=0, total_candle_count=0,
            message=f"Timeframe '{timeframe}' non supportato.",
        )

    existing_df = store.load_candles_df(symbol, timeframe)

    if start_time_ms is not None:
        effective_start_ms = start_time_ms
    elif existing_df is not None and not existing_df.empty:
        last_known_ms = int(existing_df["open_time_ms"].iloc[-1])
        effective_start_ms = last_known_ms  # ri-richiediamo anche l'ultima nota, vedi merge_and_deduplicate
    else:
        effective_start_ms = _default_start_time_ms(timeframe)

    try:
        candles = client.fetch_candles_range(
            symbol=symbol,
            interval=timeframe,
            start_time_ms=effective_start_ms,
            progress_callback=progress_callback,
        )
    except MarketDataError as exc:
        return DownloadResult(
            symbol=symbol, timeframe=timeframe, success=False,
            new_candle_count=0,
            total_candle_count=len(existing_df) if existing_df is not None else 0,
            message=str(exc),
        )
    except Exception as exc:
        logger.exception("Errore imprevisto nel download di %s %s", symbol, timeframe)
        return DownloadResult(
            symbol=symbol, timeframe=timeframe, success=False,
            new_candle_count=0,
            total_candle_count=len(existing_df) if existing_df is not None else 0,
            message=f"Errore imprevisto: {type(exc).__name__} — {exc}",
        )

    if not candles:
        return DownloadResult(
            symbol=symbol, timeframe=timeframe, success=True,
            new_candle_count=0,
            total_candle_count=len(existing_df) if existing_df is not None else 0,
            message="Nessuna nuova candela disponibile (dataset già aggiornato).",
        )

    new_df = _candles_to_df(candles)
    merged_df = merge_and_deduplicate(existing_df, new_df)

    previous_count = len(existing_df) if existing_df is not None else 0
    new_candle_count = len(merged_df) - previous_count

    store.save_candles_df(symbol, timeframe, merged_df)

    return DownloadResult(
        symbol=symbol, timeframe=timeframe, success=True,
        new_candle_count=max(new_candle_count, 0),
        total_candle_count=len(merged_df),
        message=f"{max(new_candle_count, 0)} nuove candele scaricate.",
    )
