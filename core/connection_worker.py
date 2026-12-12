"""
connection_worker.py
----------------------
Esegue la connessione a Binance e la lettura del saldo in un thread
separato da quello dell'interfaccia grafica.

Perché serve: le chiamate di rete (connect/fetch_account_snapshot)
possono richiedere da qualche centinaio di millisecondi a diversi
secondi se la rete è lenta. Eseguendole direttamente nel thread
principale di Qt, l'intera interfaccia si bloccherebbe (finestra non
risponde, nessuna animazione) per tutta la durata della chiamata.

Questo worker gira su un QThread dedicato ed emette segnali Qt per
comunicare il risultato al thread della UI in modo sicuro.
"""

import asyncio
import logging

from PySide6.QtCore import QObject, QThread, Signal

from core.binance_client import BinanceClientWrapper, BinanceConnectionError, AccountSnapshot
from core.config_manager import ApiCredentials

logger = logging.getLogger("cryptotrader.connection_worker")


class _ConnectionWorker(QObject):
    """Oggetto che esegue il lavoro effettivo; vive dentro il QThread."""

    succeeded = Signal(object, object)  # (BinanceClientWrapper, AccountSnapshot)
    failed = Signal(str)

    def __init__(self, credentials: ApiCredentials):
        super().__init__()
        self._credentials = credentials

    def run(self):
        # python-binance usa internamente asyncio per alcune operazioni
        # anche nel client "sincrono". asyncio richiede un event loop
        # registrato nel thread corrente: i QThread non ne hanno uno di
        # default (a differenza del thread principale dell'applicazione),
        # quindi lo creiamo e lo registriamo esplicitamente qui, prima
        # di qualunque chiamata a python-binance in questo thread.
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        try:
            client = BinanceClientWrapper(self._credentials)
            client.connect()
            snapshot = client.fetch_account_snapshot()
        except BinanceConnectionError as exc:
            self.failed.emit(str(exc))
            return
        except Exception as exc:
            logger.exception("Errore imprevisto nel worker di connessione")
            self.failed.emit(
                f"Errore imprevisto durante la connessione. Dettaglio: "
                f"{type(exc).__name__} — {exc}"
            )
            return
        finally:
            loop.close()

        self.succeeded.emit(client, snapshot)


class ConnectionController(QObject):
    """
    Interfaccia pubblica usata dalla UI per avviare la connessione.

    Uso tipico, da una pagina o dalla main window:

        self._controller = ConnectionController(credentials)
        self._controller.succeeded.connect(self._on_connected)
        self._controller.failed.connect(self._on_connection_failed)
        self._controller.start()

    I segnali `succeeded`/`failed` vengono ri-emessi nel thread della UI
    da Qt automaticamente (connessione cross-thread gestita dal
    framework), quindi è sicuro aggiornare i widget direttamente
    dagli slot collegati.
    """

    succeeded = Signal(object, object)  # (BinanceClientWrapper, AccountSnapshot)
    failed = Signal(str)

    def __init__(self, credentials: ApiCredentials, parent=None):
        super().__init__(parent)
        self._credentials = credentials
        self._thread = QThread()
        self._worker = _ConnectionWorker(credentials)
        self._worker.moveToThread(self._thread)

        self._thread.started.connect(self._worker.run)
        self._worker.succeeded.connect(self._on_worker_succeeded)
        self._worker.failed.connect(self._on_worker_failed)

    def start(self):
        self._thread.start()

    def _on_worker_succeeded(self, client, snapshot):
        self.succeeded.emit(client, snapshot)
        self._cleanup()

    def _on_worker_failed(self, message):
        self.failed.emit(message)
        self._cleanup()

    def _cleanup(self):
        self._thread.quit()
        self._thread.wait()
