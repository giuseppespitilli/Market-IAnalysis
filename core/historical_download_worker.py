"""
historical_download_worker.py
---------------------------------
Esegue il download/aggiornamento dei dataset storici in un thread
separato da quello dell'interfaccia grafica: un download iniziale di
anni di dati (specialmente a 1m/15m) può richiedere da decine di
secondi a diversi minuti, e bloccherebbe completamente la finestra se
eseguito nel thread della UI.

Gestisce una CODA di richieste (symbol, timeframe), elaborate una alla
volta in sequenza: questo evita di lanciare troppe richieste in
parallelo verso Binance (che rischierebbe il rate limit) ed è anche
più semplice da seguire per l'utente nella barra di progresso, che
mostra "a che punto siamo" attraverso la lista di asset richiesti.
"""

import asyncio
import logging
from typing import List, Tuple, Optional

from PySide6.QtCore import QObject, QThread, Signal

from core.market_data_client import MarketDataClient
from core.historical_data_downloader import download_dataset, DownloadResult

logger = logging.getLogger("cryptotrader.historical_download_worker")


class _DownloadWorker(QObject):

    # Emesso dopo ogni singolo asset+timeframe completato (riuscito o no).
    item_finished = Signal(object)  # DownloadResult

    # Emesso durante il download di un singolo dataset, con il numero
    # di candele scaricate finora per QUELLA combinazione (non il
    # totale della coda): utile per una barra di progresso "indeterminata
    # ma viva" quando non si conosce in anticipo il totale esatto.
    item_progress = Signal(str, str, int)  # symbol, timeframe, candele_scaricate_finora

    # Emesso una sola volta, a fine coda.
    all_finished = Signal()

    def __init__(self, raw_client, requests: List[Tuple[str, str, Optional[int]]]):
        """
        requests: lista di tuple (symbol, timeframe, start_time_ms),
        dove start_time_ms può essere None per usare il comportamento
        di default (incrementale se il dataset esiste, periodo di
        default altrimenti — vedi historical_data_downloader.download_dataset).
        """
        super().__init__()
        self._raw_client = raw_client
        self._requests = requests
        self._stop_requested = False

    def run(self):
        # Stesso motivo già visto per i worker Binance: python-binance
        # richiede un event loop asyncio registrato nel thread corrente.
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        client = MarketDataClient(raw_client=self._raw_client)

        for symbol, timeframe, start_time_ms in self._requests:
            if self._stop_requested:
                break

            def progress_callback(candle_count, _symbol=symbol, _timeframe=timeframe):
                self.item_progress.emit(_symbol, _timeframe, candle_count)

            result: DownloadResult = download_dataset(
                client, symbol, timeframe,
                start_time_ms=start_time_ms,
                progress_callback=progress_callback,
            )
            self.item_finished.emit(result)

        loop.close()
        self.all_finished.emit()

    def request_stop(self):
        """Richiede l'interruzione della coda dopo il download in corso
        (non interrompe a metà di un singolo dataset, per non lasciare
        un file Parquet scritto a metà): la prossima combinazione nella
        coda non verrà avviata."""
        self._stop_requested = True


class HistoricalDownloadController(QObject):
    """
    Interfaccia pubblica usata dalla pagina "Dati di Mercato" per
    avviare un batch di download/aggiornamenti in background.

    Uso tipico:
        controller = HistoricalDownloadController(raw_client, [
            ("BTCUSDT", "1h", None),
            ("BTCUSDT", "1d", None),
        ])
        controller.item_finished.connect(...)
        controller.item_progress.connect(...)
        controller.all_finished.connect(...)
        controller.start()
    """

    item_finished = Signal(object)  # DownloadResult
    item_progress = Signal(str, str, int)
    all_finished = Signal()

    def __init__(self, raw_client, requests: List[Tuple[str, str, Optional[int]]], parent=None):
        super().__init__(parent)
        self._thread = QThread()
        self._worker = _DownloadWorker(raw_client, requests)
        self._worker.moveToThread(self._thread)

        self._thread.started.connect(self._worker.run)
        self._worker.item_finished.connect(self.item_finished)
        self._worker.item_progress.connect(self.item_progress)
        self._worker.all_finished.connect(self._on_all_finished)

    def start(self):
        self._thread.start()

    def request_stop(self):
        self._worker.request_stop()

    def _on_all_finished(self):
        self.all_finished.emit()
        self._thread.quit()
        self._thread.wait()
