"""
market_workers.py
---------------------
Worker in background per le chiamate ai dati di mercato pubblici:
panoramica 24h, variazione 1h su watchlist, candele storiche.

Stesso pattern già usato in connection_worker.py e portfolio_worker.py:
ogni chiamata di rete gira in un QThread dedicato con un event loop
asyncio registrato (richiesto da python-binance), per non bloccare
l'interfaccia grafica.
"""

import asyncio
import logging
from typing import List, Optional

from PySide6.QtCore import QObject, QThread, Signal

from binance.client import Client

from core.market_data_client import MarketDataClient, MarketDataError

logger = logging.getLogger("cryptotrader.market_workers")


def _make_worker_controller_classes(work_fn):
    """
    Factory che costruisce una coppia di classi (Worker, Controller)
    per una funzione di lavoro `work_fn(market_client) -> risultato`.

    Evita di duplicare lo stesso identico schema QThread/QObject per
    ogni singola operazione di mercato: cambia solo cosa viene chiamato
    sul MarketDataClient.
    """

    class _Worker(QObject):
        succeeded = Signal(object)
        failed = Signal(str)

        def __init__(self, raw_client: Optional[Client]):
            super().__init__()
            self._raw_client = raw_client

        def run(self):
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            try:
                market_client = MarketDataClient(self._raw_client)
                result = work_fn(market_client)
            except MarketDataError as exc:
                self.failed.emit(str(exc))
                return
            except Exception as exc:
                logger.exception("Errore imprevisto in un market worker")
                self.failed.emit(
                    f"Errore imprevisto. Dettaglio: {type(exc).__name__} — {exc}"
                )
                return
            finally:
                loop.close()

            self.succeeded.emit(result)

    class _Controller(QObject):
        succeeded = Signal(object)
        failed = Signal(str)

        def __init__(self, raw_client: Optional[Client] = None, parent=None):
            super().__init__(parent)
            self._thread = QThread()
            self._worker = _Worker(raw_client)
            self._worker.moveToThread(self._thread)

            self._thread.started.connect(self._worker.run)
            self._worker.succeeded.connect(self._on_succeeded)
            self._worker.failed.connect(self._on_failed)

        def start(self):
            self._thread.start()

        def _on_succeeded(self, result):
            self.succeeded.emit(result)
            self._cleanup()

        def _on_failed(self, message):
            self.failed.emit(message)
            self._cleanup()

        def _cleanup(self):
            self._thread.quit()
            self._thread.wait()

    return _Worker, _Controller


def create_market_overview_controller(raw_client: Optional[Client], parent=None):
    """Crea un controller pronto per recuperare la panoramica 24h di
    tutto il mercato Spot in background."""
    _, ControllerClass = _make_worker_controller_classes(
        lambda market_client: market_client.fetch_market_overview()
    )
    return ControllerClass(raw_client, parent=parent)


def create_candles_controller(raw_client: Optional[Client], symbol: str, interval: str, limit: int = 200, parent=None):
    """Crea un controller pronto per recuperare le candele storiche di
    un simbolo in background."""
    _, ControllerClass = _make_worker_controller_classes(
        lambda market_client: market_client.fetch_candles(symbol, interval, limit)
    )
    return ControllerClass(raw_client, parent=parent)


def create_short_term_controller(raw_client: Optional[Client], symbols: List[str], parent=None):
    """
    Crea un controller pronto per calcolare la variazione 1h su una
    lista di simboli (tipicamente la watchlist dell'utente) in
    background.

    NOTA: il chiamante dovrebbe verificare rate_limiter.can_refresh(...)
    PRIMA di chiamare questa funzione, per mostrare un messaggio di
    attesa invece di avviare comunque la chiamata.
    """
    _, ControllerClass = _make_worker_controller_classes(
        lambda market_client: market_client.fetch_short_term_changes(symbols)
    )
    return ControllerClass(raw_client, parent=parent)


def create_weekly_change_controller(raw_client: Optional[Client], symbols: List[str], parent=None):
    """
    Crea un controller pronto per calcolare la variazione 1 settimana
    su una lista di simboli (tipicamente gli asset del portfolio) in
    background. Usa candele giornaliere (1d) per le ultime 7 candele:
    un costo di una chiamata per simbolo, identico a quello della
    variazione 1h, ma su una finestra più ampia.

    NOTA: come per create_short_term_controller, il chiamante dovrebbe
    verificare rate_limiter.can_refresh(...) PRIMA di chiamare questa
    funzione.
    """
    _, ControllerClass = _make_worker_controller_classes(
        lambda market_client: market_client.fetch_short_term_changes(
            symbols, interval=Client.KLINE_INTERVAL_1DAY, limit=7
        )
    )
    return ControllerClass(raw_client, parent=parent)
