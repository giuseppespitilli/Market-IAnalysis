"""
app_state.py
-------------
Stato applicativo condiviso, accessibile da qualunque pagina o
componente della UI senza dover passare riferimenti manualmente
attraverso tutta la catena di costruttori.

Per ora contiene solo il riferimento al client Binance connesso (se
presente) e l'ultima istantanea del conto. In futuro potrà contenere
anche la strategia attiva, la modalità operativa (notifica/automatica)
e le percentuali di rischio configurate.

Pattern: singleton semplice basato su istanza modulo-level, sufficiente
per un'applicazione desktop single-process come questa (non serve
nulla di più complesso tipo dependency injection).
"""

from typing import Optional

from core.binance_client import BinanceClientWrapper, AccountSnapshot


class AppState:
    def __init__(self):
        self.binance_client: Optional[BinanceClientWrapper] = None
        self.last_account_snapshot: Optional[AccountSnapshot] = None

    def set_connected(self, client: BinanceClientWrapper, snapshot: AccountSnapshot):
        self.binance_client = client
        self.last_account_snapshot = snapshot

    def set_disconnected(self):
        self.binance_client = None
        self.last_account_snapshot = None

    @property
    def is_connected(self) -> bool:
        return self.binance_client is not None and self.binance_client.is_connected()


# Istanza unica condivisa in tutta l'applicazione.
app_state = AppState()
