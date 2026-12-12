"""
portfolio_worker.py
----------------------
Esegue il recupero della composizione del portfolio (core.binance_client
.fetch_portfolio) in un thread separato da quello dell'interfaccia
grafica, per lo stesso motivo già visto in connection_worker.py: una
chiamata di rete diretta nel thread della UI bloccherebbe la finestra.
"""

import asyncio
import logging

from PySide6.QtCore import QObject, QThread, Signal

from core.binance_client import BinanceClientWrapper, BinanceConnectionError
from core.portfolio_history import record_snapshot

logger = logging.getLogger("cryptotrader.portfolio_worker")


class _PortfolioWorker(QObject):

    succeeded = Signal(object)  # PortfolioSnapshot
    failed = Signal(str)

    def __init__(self, client: BinanceClientWrapper, dust_threshold_usdt: float):
        super().__init__()
        self._client = client
        self._dust_threshold_usdt = dust_threshold_usdt

    def run(self):
        # Stesso motivo spiegato in connection_worker.py: python-binance
        # richiede un event loop asyncio registrato nel thread corrente.
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        try:
            snapshot = self._client.fetch_portfolio(self._dust_threshold_usdt)
        except BinanceConnectionError as exc:
            self.failed.emit(str(exc))
            return
        except Exception as exc:
            logger.exception("Errore imprevisto nel worker di portfolio")
            self.failed.emit(
                f"Errore imprevisto durante il recupero del portfolio. "
                f"Dettaglio: {type(exc).__name__} — {exc}"
            )
            return
        finally:
            loop.close()

        # Registriamo un punto storico ad ogni aggiornamento riuscito,
        # nel thread di lavoro (non in quello della UI): è una scrittura
        # su disco breve ma non vogliamo comunque farla nel thread
        # dell'interfaccia. Eventuali errori di scrittura sono già
        # gestiti internamente da record_snapshot (loggati, non
        # propagati): non devono far fallire la visualizzazione dei
        # dati correnti del portfolio.
        record_snapshot(snapshot.total_value_usdt, snapshot.total_value_eur)

        self.succeeded.emit(snapshot)


class PortfolioController(QObject):
    """
    Interfaccia pubblica usata dalla pagina Portfolio per avviare il
    recupero dati in background.

    Uso tipico:

        self._controller = PortfolioController(binance_client)
        self._controller.succeeded.connect(self._on_portfolio_loaded)
        self._controller.failed.connect(self._on_portfolio_failed)
        self._controller.start()
    """

    succeeded = Signal(object)  # PortfolioSnapshot
    failed = Signal(str)

    def __init__(self, client: BinanceClientWrapper, dust_threshold_usdt: float = 1.0, parent=None):
        super().__init__(parent)
        self._thread = QThread()
        self._worker = _PortfolioWorker(client, dust_threshold_usdt)
        self._worker.moveToThread(self._thread)

        self._thread.started.connect(self._worker.run)
        self._worker.succeeded.connect(self._on_worker_succeeded)
        self._worker.failed.connect(self._on_worker_failed)

    def start(self):
        self._thread.start()

    def _on_worker_succeeded(self, snapshot):
        self.succeeded.emit(snapshot)
        self._cleanup()

    def _on_worker_failed(self, message):
        self.failed.emit(message)
        self._cleanup()

    def _cleanup(self):
        self._thread.quit()
        self._thread.wait()
