"""
market_data_client.py
-------------------------
Accesso ai dati di mercato pubblici di Binance: ticker 24h, candele
storiche, variazione di prezzo su intervalli più brevi (1h).

A differenza di binance_client.py (account, saldo, portfolio), questi
endpoint sono PUBBLICI e non richiedono autenticazione: funzionano
anche senza chiavi API configurate. Per questo motivo questo client
può creare una propria istanza "anonima" di python-binance se non gli
viene fornito un client già autenticato.

Tutte le chiamate aggiornano core.rate_limiter con il peso consumato
(letto dagli header di risposta), e le chiamate che iterano su più
simboli (variazione 1h) vengono limitate a un piccolo insieme di
simboli (la watchlist), mai a tutto il mercato.
"""

import logging
from dataclasses import dataclass
from typing import List, Optional

from binance.client import Client
from binance.exceptions import BinanceAPIException, BinanceRequestException

from core.rate_limiter import rate_limiter

logger = logging.getLogger("cryptotrader.market_data")


class MarketDataError(Exception):
    """Eccezione applicativa per errori nel recupero dei dati di mercato,
    con messaggio già pensato per essere mostrato nella UI."""
    pass


@dataclass
class TickerInfo:
    """Variazione 24h di una singola coppia, come riportata da Binance."""
    symbol: str
    last_price: float
    price_change_percent: float
    quote_volume: float  # volume nelle ultime 24h, espresso nella quote currency (es. USDT)


@dataclass
class ShortTermChange:
    """Variazione di prezzo calcolata da noi su una finestra più breve
    (es. 1 ora), a partire dalle candele storiche di un singolo simbolo."""
    symbol: str
    change_percent: float


@dataclass
class Candle:
    open_time_ms: int
    open: float
    high: float
    low: float
    close: float
    volume: float


def _describe_exception(exc: Exception) -> str:
    if isinstance(exc, BinanceAPIException):
        status_code = getattr(exc, "status_code", None)
        error_code = getattr(exc, "code", None)
        message = getattr(exc, "message", None) or str(exc)
        parts = []
        if status_code is not None:
            parts.append(f"HTTP {status_code}")
        if error_code is not None:
            parts.append(f"codice Binance {error_code}")
        detail = ", ".join(parts) if parts else "dettagli non disponibili"
        return f"{detail} — {message}"
    if isinstance(exc, BinanceRequestException):
        return f"Errore di richiesta/rete — {exc}"
    return f"{type(exc).__name__} — {exc}"


class MarketDataClient:

    def __init__(self, raw_client: Optional[Client] = None):
        """
        raw_client: se fornito (es. da BinanceClientWrapper.get_raw_client()),
        viene riutilizzato. Altrimenti viene creata una connessione
        pubblica anonima, sufficiente per i soli endpoint di mercato.
        """
        self._client = raw_client if raw_client is not None else Client()

    def _track_response_weight(self):
        """
        Tenta di leggere il peso usato dall'ultima risposta HTTP
        (header 'X-MBX-USED-WEIGHT-1M') e lo registra nel rate limiter
        condiviso.

        NOTA: il modo esatto in cui python-binance espone gli header
        della risposta più recente può variare leggermente tra versioni
        della libreria (es. client.response.headers vs altri attributi
        interni). Per questo il blocco è scritto in modo defensivo:
        se la lettura fallisce per qualunque motivo, semplicemente non
        aggiorniamo la stima del peso, senza interrompere l'operazione
        principale (che ha già i suoi dati ed è comunque riuscita).
        Se in fase di test risultasse che il peso non viene mai letto
        correttamente, è un buon punto da rivedere insieme controllando
        la versione esatta di python-binance installata.
        """
        try:
            response = getattr(self._client, "response", None)
            headers = getattr(response, "headers", None) if response is not None else None
            if headers:
                used_weight = headers.get("X-MBX-USED-WEIGHT-1M")
                if used_weight is not None:
                    rate_limiter.update_used_weight(int(used_weight))
        except (AttributeError, ValueError, TypeError):
            pass

    # ------------------------------------------------------------------
    def fetch_market_overview(self) -> List[TickerInfo]:
        """
        Recupera la variazione 24h di TUTTE le coppie del mercato Spot
        in una singola chiamata (peso contenuto). Da qui il chiamante
        potrà filtrare per quote asset (es. solo *USDT) ed estrarre i
        top gainers/losers.
        """
        try:
            raw_tickers = self._client.get_ticker()
        except (BinanceAPIException, BinanceRequestException) as exc:
            detail = _describe_exception(exc)
            logger.error("Errore durante fetch_market_overview(): %s", detail)
            raise MarketDataError(
                f"Impossibile recuperare la panoramica di mercato. Dettaglio: {detail}"
            ) from exc

        self._track_response_weight()

        results = []
        for t in raw_tickers:
            try:
                results.append(
                    TickerInfo(
                        symbol=t["symbol"],
                        last_price=float(t["lastPrice"]),
                        price_change_percent=float(t["priceChangePercent"]),
                        quote_volume=float(t["quoteVolume"]),
                    )
                )
            except (KeyError, TypeError, ValueError):
                continue

        return results

    # ------------------------------------------------------------------
    def fetch_short_term_changes(
        self,
        symbols: List[str],
        interval: str = Client.KLINE_INTERVAL_1MINUTE,
        limit: int = 60,
    ) -> List[ShortTermChange]:
        """
        Calcola la variazione percentuale tra la prima e l'ultima
        candela disponibile per ogni simbolo indicato, nell'intervallo
        e numero di candele richiesti.

        Di default (nessun parametro) calcola la variazione 1 ora con
        candele a 1 minuto (comportamento storico di questo metodo,
        usato dalla pagina Mercati per la watchlist). Per altre
        finestre, es. 1 settimana, passare interval=Client.
        KLINE_INTERVAL_1DAY e limit=7 (usato dalla pagina Portfolio).

        Pensata per essere chiamata SOLO su una lista breve di simboli,
        non su tutto il mercato: ogni simbolo richiede una chiamata
        separata, quindi il costo cresce linearmente con il numero di
        simboli.
        """
        results = []
        for symbol in symbols:
            try:
                klines = self._client.get_klines(
                    symbol=symbol,
                    interval=interval,
                    limit=limit,
                )
            except (BinanceAPIException, BinanceRequestException) as exc:
                detail = _describe_exception(exc)
                logger.warning(
                    "Variazione non disponibile per %s: %s", symbol, detail
                )
                continue

            self._track_response_weight()

            if len(klines) < 2:
                continue

            try:
                open_price = float(klines[0][1])
                close_price = float(klines[-1][4])
            except (IndexError, TypeError, ValueError):
                continue

            if open_price == 0:
                continue

            change_percent = (close_price - open_price) / open_price * 100
            results.append(ShortTermChange(symbol=symbol, change_percent=change_percent))

        return results

    # ------------------------------------------------------------------
    def fetch_candles_range(
        self,
        symbol: str,
        interval: str,
        start_time_ms: int,
        end_time_ms: Optional[int] = None,
        progress_callback=None,
    ) -> List[Candle]:
        """
        Recupera TUTTE le candele tra start_time_ms e end_time_ms (o
        fino ad ora, se end_time_ms è None), paginando automaticamente
        le chiamate a get_klines: Binance restituisce al massimo 1000
        candele per chiamata, quindi per range ampi (es. anni di dati
        a 1h) servono più chiamate consecutive, ciascuna che riparte
        da dove si è fermata la precedente.

        progress_callback: funzione opzionale chiamata dopo ogni pagina
        scaricata con (candele_scaricate_finora: int), utile per
        aggiornare una barra di progresso nella UI durante download
        che possono richiedere diversi minuti.

        Solleva MarketDataError se anche un solo blocco fallisce: un
        download storico parziale e silenzioso sarebbe peggio di un
        errore esplicito, perché l'utente potrebbe non notare che
        mancano dei dati nel mezzo della serie.
        """
        all_candles: List[Candle] = []
        current_start = start_time_ms
        max_candles_per_call = 1000

        while True:
            try:
                klines = self._client.get_klines(
                    symbol=symbol,
                    interval=interval,
                    startTime=current_start,
                    endTime=end_time_ms,
                    limit=max_candles_per_call,
                )
            except (BinanceAPIException, BinanceRequestException) as exc:
                detail = _describe_exception(exc)
                logger.error(
                    "Errore durante fetch_candles_range(%s, %s): %s", symbol, interval, detail
                )
                raise MarketDataError(
                    f"Impossibile recuperare le candele storiche per {symbol}. Dettaglio: {detail}"
                ) from exc

            self._track_response_weight()

            if not klines:
                break

            page_candles = []
            for k in klines:
                try:
                    page_candles.append(
                        Candle(
                            open_time_ms=int(k[0]),
                            open=float(k[1]),
                            high=float(k[2]),
                            low=float(k[3]),
                            close=float(k[4]),
                            volume=float(k[5]),
                        )
                    )
                except (IndexError, TypeError, ValueError):
                    continue

            if not page_candles:
                break

            all_candles.extend(page_candles)

            if progress_callback is not None:
                progress_callback(len(all_candles))

            # La pagina successiva riparte dalla candela subito dopo
            # l'ultima ricevuta. Avanzare di "+1 ms" rispetto all'ultimo
            # open_time evita di richiedere di nuovo l'ultima candela
            # già ottenuta (Binance include l'estremo start nei risultati).
            last_open_time = page_candles[-1].open_time_ms
            current_start = last_open_time + 1

            # Condizioni di terminazione: abbiamo raggiunto/superato la
            # fine richiesta, oppure la pagina ricevuta era più corta
            # del massimo (segno che non ci sono altre candele dopo).
            if end_time_ms is not None and current_start >= end_time_ms:
                break
            if len(klines) < max_candles_per_call:
                break

        return all_candles

    # ------------------------------------------------------------------
    def fetch_candles(self, symbol: str, interval: str, limit: int = 200) -> List[Candle]:
        """
        Recupera le candele storiche per un simbolo e un intervallo
        (es. '1m', '5m', '15m', '1h', '4h', '1d' — usare le costanti
        Client.KLINE_INTERVAL_* del chiamante per evitare errori di
        battitura nella stringa).
        """
        try:
            klines = self._client.get_klines(
                symbol=symbol,
                interval=interval,
                limit=limit,
            )
        except (BinanceAPIException, BinanceRequestException) as exc:
            detail = _describe_exception(exc)
            logger.error("Errore durante fetch_candles(%s): %s", symbol, detail)
            raise MarketDataError(
                f"Impossibile recuperare le candele per {symbol}. Dettaglio: {detail}"
            ) from exc

        self._track_response_weight()

        candles = []
        for k in klines:
            try:
                candles.append(
                    Candle(
                        open_time_ms=int(k[0]),
                        open=float(k[1]),
                        high=float(k[2]),
                        low=float(k[3]),
                        close=float(k[4]),
                        volume=float(k[5]),
                    )
                )
            except (IndexError, TypeError, ValueError):
                continue

        return candles
