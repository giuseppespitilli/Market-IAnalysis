"""
notification_worker.py
--------------------------
Esegue l'invio di una notifica (tramite core.notification_service) in
un thread separato da quello dell'interfaccia grafica, per lo stesso
motivo già visto per le chiamate Binance: una richiesta di rete diretta
nel thread della UI bloccherebbe la finestra per la durata della
chiamata HTTP verso Telegram.

A differenza dei worker Binance, qui non serve creare un event loop
asyncio: il client Telegram usa solo `urllib` (sincrono, libreria
standard), che non ha questo requisito.
"""

from PySide6.QtCore import QObject, QThread, Signal

from core.notification_service import send_notification, NotificationResult


class _NotificationWorker(QObject):

    finished = Signal(object)  # NotificationResult

    def __init__(self, text: str):
        super().__init__()
        self._text = text

    def run(self):
        result: NotificationResult = send_notification(self._text)
        self.finished.emit(result)


class NotificationController(QObject):
    """
    Interfaccia pubblica usata dalla UI per inviare una notifica senza
    bloccare l'interfaccia.

    Uso tipico:
        self._controller = NotificationController("Messaggio di test")
        self._controller.finished.connect(self._on_notification_finished)
        self._controller.start()
    """

    finished = Signal(object)  # NotificationResult

    def __init__(self, text: str, parent=None):
        super().__init__(parent)
        self._thread = QThread()
        self._worker = _NotificationWorker(text)
        self._worker.moveToThread(self._thread)

        self._thread.started.connect(self._worker.run)
        self._worker.finished.connect(self._on_worker_finished)

    def start(self):
        self._thread.start()

    def _on_worker_finished(self, result):
        self.finished.emit(result)
        self._thread.quit()
        self._thread.wait()
