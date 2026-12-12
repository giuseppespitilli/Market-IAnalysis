"""
rate_limiter.py
------------------
Protezione contro il superamento dei rate limit di Binance.

Binance usa un sistema "a peso": ogni endpoint costa un certo numero
di punti, e l'account ha un tetto massimo di peso consumabile per
finestra di un minuto. Le risposte HTTP includono l'header
'X-MBX-USED-WEIGHT-1M' con il peso già consumato nell'ultimo minuto:
lo leggiamo per sapere quanto margine resta, invece di indovinare.

Questo modulo offre due protezioni complementari:

  1. Throttling temporale: impone un intervallo minimo tra due
     richieste "pesanti" consecutive (es. il pulsante Aggiorna premuto
     ripetutamente non genera un burst di chiamate).
  2. Soglia di sicurezza sul peso: se il peso usato riportato da
     Binance supera una soglia di allarme, blocchiamo nuove richieste
     "opzionali" (come il calcolo della variazione 1h) finché il
     peso non si è alleggerito, restituendo un messaggio chiaro.

Lo stato è condiviso (singleton a livello di modulo) perché il limite
è per-account/IP su Binance, non per singola pagina della nostra app.
"""

import time
import threading


# Soglia di allarme: Binance assegna tipicamente fino a alcune migliaia
# di punti di peso per minuto agli account standard. Restiamo larghi
# e prudenti: sopra questa soglia, le chiamate opzionali vengono bloccate.
WEIGHT_WARNING_THRESHOLD = 1000

# Intervallo minimo, in secondi, tra due richieste manuali consecutive
# di tipo "Aggiorna" sulla stessa risorsa (best/worst, watchlist 1h).
MIN_SECONDS_BETWEEN_REFRESHES = 8.0


class RateLimiter:
    def __init__(self):
        self._lock = threading.Lock()
        self._last_used_weight = 0
        self._last_refresh_timestamp = {}  # chiave logica -> timestamp ultimo refresh

    def update_used_weight(self, used_weight: int):
        """Da chiamare ogni volta che riceviamo una risposta da Binance,
        passando il valore letto dall'header X-MBX-USED-WEIGHT-1M."""
        with self._lock:
            self._last_used_weight = used_weight

    def get_used_weight(self) -> int:
        with self._lock:
            return self._last_used_weight

    def is_weight_safe(self) -> bool:
        """Restituisce False se il peso usato nell'ultimo minuto è
        sopra la soglia di allarme: in quel caso le chiamate opzionali
        (come la variazione 1h) dovrebbero essere evitate."""
        return self.get_used_weight() < WEIGHT_WARNING_THRESHOLD

    def can_refresh(self, key: str) -> bool:
        """Controlla se è passato abbastanza tempo dall'ultimo refresh
        identificato da `key` (es. 'market_overview', 'watchlist_1h')."""
        with self._lock:
            last = self._last_refresh_timestamp.get(key, 0)
            return (time.monotonic() - last) >= MIN_SECONDS_BETWEEN_REFRESHES

    def seconds_until_next_refresh(self, key: str) -> float:
        with self._lock:
            last = self._last_refresh_timestamp.get(key, 0)
            remaining = MIN_SECONDS_BETWEEN_REFRESHES - (time.monotonic() - last)
            return max(0.0, remaining)

    def mark_refreshed(self, key: str):
        with self._lock:
            self._last_refresh_timestamp[key] = time.monotonic()


# Istanza unica condivisa in tutta l'applicazione.
rate_limiter = RateLimiter()
