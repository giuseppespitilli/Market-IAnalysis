"""
binance_client.py
-------------------
Wrapper minimale sopra la libreria python-binance per le operazioni
di cui abbiamo bisogno in questa fase: testare la connessione e
leggere il saldo del conto Spot.

Tutte le chiamate verso Binance passano da qui, così in futuro,
quando aggiungeremo l'esecuzione di ordini reali, avremo un solo
punto del codice da rivedere con attenzione per la sicurezza.

NOTA: in questa fase usiamo SOLO endpoint di lettura (account info).
Nessun ordine viene inviato da questo modulo.
"""

import logging
from dataclasses import dataclass
from typing import Optional

from binance.client import Client
from binance.exceptions import BinanceAPIException, BinanceRequestException

from core.config_manager import ApiCredentials

logger = logging.getLogger("cryptotrader.binance")


@dataclass
class AccountSnapshot:
    """Istantanea minimale dello stato del conto, usata per popolare
    la status bar e la dashboard."""
    total_balance_usdt: float
    can_trade: bool


@dataclass
class PortfolioHolding:
    """Una singola riga di possesso: un asset, la quantità totale
    posseduta (free + locked), il suo controvalore stimato in USDT e
    in EUR, e se proviene da un prodotto Simple Earn (flessibile)
    invece che dal wallet Spot puro.

    is_earn: True se l'asset Binance ha il prefisso "LD" (es. LDBTC),
        che indica una posizione in Simple Earn flessibile. La
        quantità memorizzata qui è già quella del token LD (che
        corrisponde 1:1 all'asset reale depositato, interessi
        maturati incrementano direttamente questo saldo)."""
    asset: str
    quantity: float
    value_usdt: float
    value_eur: float
    is_earn: bool = False


@dataclass
class PortfolioSnapshot:
    """
    Composizione completa del portfolio Spot (incluse le posizioni
    Simple Earn flessibile, rilevate tramite il prefisso "LD").

    holdings: asset sopra la soglia "polvere", ordinati per valore
              decrescente.
    dust_value_usdt: somma del controvalore degli asset sotto soglia,
              raggruppati in un'unica riga "Altri asset minori".
    unpriced_assets: asset posseduti per cui non siamo riusciti a
              trovare un prezzo (né diretto né tramite BTC): vengono
              esclusi dal totale e segnalati a parte, invece di essere
              ignorati silenziosamente o stimati con un valore falso.
    total_value_usdt: somma di holdings + dust (esclude unpriced).
    total_value_eur: stesso totale, convertito in EUR al tasso corrente.
    eur_usdt_rate: tasso EUR/USDT usato per la conversione (1 USDT = X EUR),
              utile da mostrare in UI per trasparenza sul cambio applicato.
              None se non è stato possibile recuperarlo (in quel caso
              tutti i value_eur saranno 0.0, non un valore inventato).
    """
    holdings: list
    dust_value_usdt: float
    unpriced_assets: list
    total_value_usdt: float
    total_value_eur: float
    eur_usdt_rate: Optional[float]


class BinanceConnectionError(Exception):
    """Eccezione applicativa: avvolge gli errori della libreria
    python-binance con un messaggio comprensibile per la UI.

    NOTA DI DEBUG (temporanea): per capire perché la connessione non
    funziona, qui includiamo anche il codice di errore e il messaggio
    originale restituiti da Binance. Questo NON espone le chiavi API
    (non compaiono mai in questi messaggi), solo informazioni sulla
    natura dell'errore. Una volta risolto il problema, potremo tornare
    a un messaggio più "pulito" per l'utente finale."""
    pass


def _describe_exception(exc: Exception) -> str:
    """
    Costruisce una descrizione leggibile dell'eccezione per il debug.

    Per BinanceAPIException: includono status_code HTTP e code Binance
    (es. -2015 = permessi non validi, -1021 = timestamp/recvWindow,
    -1022 = firma non valida) più il messaggio testuale di Binance.
    Per BinanceRequestException (errori di rete/parsing) e altri
    errori generici, restituisce tipo ed eventuale messaggio.
    """
    if isinstance(exc, BinanceAPIException):
        parts = []
        status_code = getattr(exc, "status_code", None)
        error_code = getattr(exc, "code", None)
        message = getattr(exc, "message", None) or str(exc)
        if status_code is not None:
            parts.append(f"HTTP {status_code}")
        if error_code is not None:
            parts.append(f"codice Binance {error_code}")
        detail = ", ".join(parts) if parts else "dettagli non disponibili"
        return f"{detail} — {message}"

    if isinstance(exc, BinanceRequestException):
        return f"Errore di richiesta/rete — {exc}"

    return f"{type(exc).__name__} — {exc}"


class BinanceClientWrapper:
    """
    Wrapper sul client Spot di python-binance.

    Si occupa solo di:
      - creare la connessione a partire dalle credenziali
      - verificare che la connessione funzioni
      - leggere il saldo del conto

    L'esecuzione di ordini reali (buy/sell) sarà aggiunta in un secondo
    momento in un modulo separato (es. order_executor.py), dopo aver
    completato strategia e backtesting.
    """

    def __init__(self, credentials: ApiCredentials):
        self._credentials = credentials
        self._client: Optional[Client] = None

    def connect(self) -> None:
        """
        Inizializza il client e verifica la connessione con una chiamata
        leggera (ping + lettura permessi account). Solleva
        BinanceConnectionError se qualcosa va storto, con un messaggio
        pensato per essere mostrato direttamente nella UI.
        """
        try:
            self._client = Client(
                self._credentials.api_key,
                self._credentials.api_secret,
            )
            # Verifica che l'orario locale sia sincronizzato con quello
            # del server Binance: è una causa comune di errori di firma
            # delle richieste, utile distinguerla da una chiave errata.
            self._client.ping()
        except (BinanceAPIException, BinanceRequestException) as exc:
            self._client = None
            detail = _describe_exception(exc)
            logger.error("Errore durante connect()/ping(): %s", detail)
            raise BinanceConnectionError(
                f"Connessione a Binance non riuscita. Dettaglio: {detail}"
            ) from exc
        except Exception as exc:
            self._client = None
            detail = _describe_exception(exc)
            logger.error("Errore imprevisto durante connect(): %s", detail)
            raise BinanceConnectionError(
                f"Errore imprevisto durante la connessione a Binance. "
                f"Dettaglio: {detail}"
            ) from exc

    def is_connected(self) -> bool:
        return self._client is not None

    def get_raw_client(self) -> Optional[Client]:
        """
        Espone il client python-binance sottostante, già connesso.

        Usato da core.market_data_client per riutilizzare la stessa
        connessione per le chiamate di dati di mercato (ticker, candele),
        evitando di autenticarsi una seconda volta.
        """
        return self._client

    def fetch_account_snapshot(self) -> AccountSnapshot:
        """
        Recupera un'istantanea minimale del conto Spot: saldo totale
        stimato in USDT e se l'account ha il trading abilitato.

        Solleva BinanceConnectionError se il client non è ancora
        connesso o se la chiamata fallisce (es. permesso "Enable
        Reading" non attivo sulla chiave).
        """
        if self._client is None:
            raise BinanceConnectionError(
                "Nessuna connessione attiva con Binance. Connettiti prima "
                "di richiedere i dati del conto."
            )

        try:
            account_info = self._client.get_account()
        except (BinanceAPIException, BinanceRequestException) as exc:
            detail = _describe_exception(exc)
            logger.error("Errore durante get_account(): %s", detail)
            raise BinanceConnectionError(
                f"Impossibile leggere i dati del conto. Dettaglio: {detail}"
            ) from exc

        can_trade = bool(account_info.get("canTrade", False))

        total_balance_usdt = self._estimate_total_balance_usdt(account_info)

        return AccountSnapshot(
            total_balance_usdt=total_balance_usdt,
            can_trade=can_trade,
        )

    def fetch_portfolio(self, dust_threshold_usdt: float = 1.0) -> "PortfolioSnapshot":
        """
        Calcola la composizione completa del portfolio Spot, incluse le
        posizioni Simple Earn flessibile (asset con prefisso "LD", es.
        LDBTC): per ognuna, determina il controvalore in USDT e in EUR
        usando i prezzi di mercato correnti, raggruppa gli asset sotto
        la soglia indicata come "polvere", e segnala separatamente gli
        asset per cui non è stato possibile trovare un prezzo.

        Solleva BinanceConnectionError se il client non è connesso o
        se la chiamata get_account() fallisce. Eventuali fallimenti nel
        recupero del prezzo di un singolo asset NON interrompono il
        calcolo: quell'asset finisce semplicemente in unpriced_assets.
        """
        if self._client is None:
            raise BinanceConnectionError(
                "Nessuna connessione attiva con Binance. Connettiti prima "
                "di richiedere i dati del portfolio."
            )

        try:
            account_info = self._client.get_account()
            all_prices = self._client.get_all_tickers()
        except (BinanceAPIException, BinanceRequestException) as exc:
            detail = _describe_exception(exc)
            logger.error("Errore durante fetch_portfolio(): %s", detail)
            raise BinanceConnectionError(
                f"Impossibile leggere i dati del portfolio. Dettaglio: {detail}"
            ) from exc

        # Mappa simbolo -> prezzo, per lookup rapidi (es. "BTCUSDT" -> 67000.0)
        price_map = {}
        for ticker in all_prices:
            try:
                price_map[ticker["symbol"]] = float(ticker["price"])
            except (KeyError, TypeError, ValueError):
                continue

        eur_usdt_rate = self._resolve_eur_usdt_rate(price_map)

        stable_assets = {"USDT", "BUSD", "USDC"}

        priced_holdings = []
        unpriced_assets = []

        for balance in account_info.get("balances", []):
            raw_asset = balance.get("asset")
            try:
                quantity = float(balance.get("free", 0)) + float(balance.get("locked", 0))
            except (TypeError, ValueError):
                continue

            if quantity <= 0:
                continue

            # Gli asset Simple Earn flessibile compaiono nel wallet Spot
            # con il prefisso "LD" (es. LDBTC per una posizione in BTC).
            # Il prefisso non è un asset tradabile: per trovare un
            # prezzo dobbiamo riferirci all'asset reale sottostante,
            # mantenendo però la quantità del token LD (che corrisponde
            # 1:1 al capitale+interessi accumulati in quel prodotto).
            is_earn = raw_asset.startswith("LD") and len(raw_asset) > 2
            underlying_asset = raw_asset[2:] if is_earn else raw_asset

            value_usdt = self._resolve_asset_value_usdt(
                underlying_asset, quantity, price_map, stable_assets
            )

            if value_usdt is None:
                unpriced_assets.append(raw_asset)
                continue

            value_eur = value_usdt * eur_usdt_rate if eur_usdt_rate is not None else 0.0

            # Nel display teniamo il nome dell'asset reale (es. "BTC"),
            # non il token tecnico "LDBTC": è quello che l'utente
            # riconosce, con l'origine "Earn" segnalata a parte tramite
            # is_earn invece che nel nome stesso.
            priced_holdings.append(
                PortfolioHolding(
                    asset=underlying_asset,
                    quantity=quantity,
                    value_usdt=value_usdt,
                    value_eur=value_eur,
                    is_earn=is_earn,
                )
            )

        priced_holdings.sort(key=lambda h: h.value_usdt, reverse=True)

        holdings_above_threshold = [
            h for h in priced_holdings if h.value_usdt >= dust_threshold_usdt
        ]
        dust_holdings = [
            h for h in priced_holdings if h.value_usdt < dust_threshold_usdt
        ]
        dust_value_usdt = sum(h.value_usdt for h in dust_holdings)

        total_value_usdt = sum(h.value_usdt for h in holdings_above_threshold) + dust_value_usdt
        total_value_eur = total_value_usdt * eur_usdt_rate if eur_usdt_rate is not None else 0.0

        return PortfolioSnapshot(
            holdings=holdings_above_threshold,
            dust_value_usdt=dust_value_usdt,
            unpriced_assets=unpriced_assets,
            total_value_usdt=total_value_usdt,
            total_value_eur=total_value_eur,
            eur_usdt_rate=eur_usdt_rate,
        )

    def _resolve_eur_usdt_rate(self, price_map: dict) -> Optional[float]:
        """
        Determina quanti EUR vale 1 USDT, usando la coppia EURUSDT
        (prezzo di 1 EUR in USDT) e invertendola. Restituisce None se
        la coppia non è disponibile, invece di inventare un tasso.
        """
        eur_usdt_symbol = "EURUSDT"
        if eur_usdt_symbol not in price_map or price_map[eur_usdt_symbol] <= 0:
            return None
        # price_map["EURUSDT"] = quanti USDT vale 1 EUR.
        # Vogliamo l'inverso: quanti EUR vale 1 USDT.
        return 1.0 / price_map[eur_usdt_symbol]

    def _resolve_asset_value_usdt(
        self,
        asset: str,
        quantity: float,
        price_map: dict,
        stable_assets: set,
    ) -> Optional[float]:
        """
        Determina il controvalore in USDT di una quantità di un asset.

        Ordine di tentativo:
          1. L'asset è già una stablecoin (USDT/BUSD/USDC) -> valore 1:1
          2. Esiste una coppia diretta ASSETUSDT -> usa quel prezzo
          3. Esiste una coppia ASSETBTC e BTCUSDT -> conversione indiretta
             tramite BTC (utile per asset minori non quotati direttamente
             in USDT, ma quasi sempre quotati in BTC)
          4. Nessuna delle precedenti -> restituisce None (asset
             "unpriced", non un valore stimato a casaccio)

        Nota: il parametro `asset` qui è già l'asset "reale" (es. "BTC"),
        con un eventuale prefisso "LD" di Simple Earn già rimosso dal
        chiamante (fetch_portfolio) prima di invocare questo metodo.
        """
        if asset in stable_assets:
            return quantity

        direct_symbol = f"{asset}USDT"
        if direct_symbol in price_map:
            return quantity * price_map[direct_symbol]

        via_btc_symbol = f"{asset}BTC"
        btc_usdt_symbol = "BTCUSDT"
        if via_btc_symbol in price_map and btc_usdt_symbol in price_map:
            asset_in_btc = price_map[via_btc_symbol]
            btc_in_usdt = price_map[btc_usdt_symbol]
            return quantity * asset_in_btc * btc_in_usdt

        return None

    def _estimate_total_balance_usdt(self, account_info: dict) -> float:
        """
        Stima approssimativa del saldo totale in USDT, somma diretta
        dei soli asset già denominati in stablecoin USD (USDT/BUSD/USDC).

        Per una stima completa che includa anche le altre crypto
        possedute (BTC, ETH, ecc. convertite al prezzo corrente) servirà
        in futuro incrociare questi saldi con i prezzi di mercato correnti:
        funzionalità che aggiungeremo quando costruiremo la pagina
        Portfolio.
        """
        stable_assets = {"USDT", "BUSD", "USDC"}
        total = 0.0

        for balance in account_info.get("balances", []):
            asset = balance.get("asset")
            if asset in stable_assets:
                try:
                    free = float(balance.get("free", 0))
                    locked = float(balance.get("locked", 0))
                    total += free + locked
                except (TypeError, ValueError):
                    continue

        return total
