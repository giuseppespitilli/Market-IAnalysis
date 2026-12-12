"""
chat_id_lookup_worker.py
---------------------------
Esegue il recupero automatico del chat_id Telegram (tramite
core.telegram_notifier.fetch_latest_chat_id) in un thread separato,
per non bloccare la UI durante la chiamata di rete.
"""

from PySide6.QtCore import QObject, QThread, Signal

from core.telegram_notifier import fetch_latest_chat_id, ChatIdLookupResult


class _ChatIdLookupWorker(QObject):

    finished = Signal(object)  # ChatIdLookupResult

    def __init__(self, bot_token: str):
        super().__init__()
        self._bot_token = bot_token

    def run(self):
        result: ChatIdLookupResult = fetch_latest_chat_id(self._bot_token)
        self.finished.emit(result)


class ChatIdLookupController(QObject):
    """
    Interfaccia pubblica usata dalla UI per recuperare il chat_id senza
    bloccare l'interfaccia.

    Uso tipico:
        self._controller = ChatIdLookupController(bot_token)
        self._controller.finished.connect(self._on_lookup_finished)
        self._controller.start()
    """

    finished = Signal(object)  # ChatIdLookupResult

    def __init__(self, bot_token: str, parent=None):
        super().__init__(parent)
        self._thread = QThread()
        self._worker = _ChatIdLookupWorker(bot_token)
        self._worker.moveToThread(self._thread)

        self._thread.started.connect(self._worker.run)
        self._worker.finished.connect(self._on_worker_finished)

    def start(self):
        self._thread.start()

    def _on_worker_finished(self, result):
        self.finished.emit(result)
        self._thread.quit()
        self._thread.wait()
