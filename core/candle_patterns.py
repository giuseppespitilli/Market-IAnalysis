"""
candle_patterns.py
---------------------
Riconoscimento di pattern di candele giapponesi classici, a partire
da un DataFrame OHLC (le stesse colonne usate da market_data_store:
open_time_ms, open, high, low, close, volume).

Ogni funzione `detect_*` riceve il DataFrame completo e restituisce
una Series booleana della stessa lunghezza: True nelle righe (candele)
dove il pattern è terminato (es. per un pattern a 3 candele come la
Morning Star, il True compare sull'indice della terza candela, non
sulla prima).

Le soglie geometriche usate (es. "l'ombra inferiore deve essere almeno
2 volte il corpo") sono le definizioni standard più comuni in
letteratura tecnica. Sono parametrizzabili (con default sensati) così
da poter sperimentare soglie diverse senza modificare il codice.

NOTA IMPORTANTE SULL'INTERPRETAZIONE: il riconoscimento qui è PURAMENTE
geometrico (forma delle candele). Alcuni pattern (es. Hammer vs Hanging
Man, Inverted Hammer vs Shooting Star) sono geometricamente IDENTICI:
la loro classificazione "corretta" dipende dal trend che precede la
candela (un hammer si forma in un trend ribassista, un hanging man in
un trend rialzista, ecc.). Per questo ogni funzione restituisce ANCHE
il pattern "grezzo" (solo forma) e, dove rilevante, una versione che
incorpora un controllo di trend minimo (vedi `_is_downtrend`/
`_is_uptrend`), per distinguere le due letture invece di confonderle.
"""

import pandas as pd


# ---------------------------------------------------------------------------
# Funzioni di supporto geometriche
# ---------------------------------------------------------------------------

def _body_size(df: pd.DataFrame) -> pd.Series:
    return (df["close"] - df["open"]).abs()


def _candle_range(df: pd.DataFrame) -> pd.Series:
    return df["high"] - df["low"]


def _upper_shadow(df: pd.DataFrame) -> pd.Series:
    return df["high"] - df[["open", "close"]].max(axis=1)


def _lower_shadow(df: pd.DataFrame) -> pd.Series:
    return df[["open", "close"]].min(axis=1) - df["low"]


def _is_bullish(df: pd.DataFrame) -> pd.Series:
    return df["close"] > df["open"]


def _is_bearish(df: pd.DataFrame) -> pd.Series:
    return df["close"] < df["open"]


def _is_downtrend(df: pd.DataFrame, lookback: int = 3) -> pd.Series:
    """
    Approssimazione semplice di "trend ribassista precedente": il
    prezzo di chiusura della candela precedente è più basso della
    chiusura di `lookback` candele prima di quella. Una definizione
    di trend più sofisticata (es. basata su medie mobili) potrà essere
    aggiunta in futuro senza cambiare l'interfaccia delle funzioni
    detect_* che la usano.
    """
    return df["close"].shift(1) < df["close"].shift(1 + lookback)


def _is_uptrend(df: pd.DataFrame, lookback: int = 3) -> pd.Series:
    return df["close"].shift(1) > df["close"].shift(1 + lookback)


# ---------------------------------------------------------------------------
# Pattern a singola candela
# ---------------------------------------------------------------------------

def detect_hammer(
    df: pd.DataFrame,
    body_to_range_max: float = 0.3,
    lower_shadow_to_body_min: float = 2.0,
    upper_shadow_to_body_max: float = 0.3,
    require_downtrend: bool = True,
    trend_lookback: int = 3,
) -> pd.Series:
    """
    Hammer: corpo piccolo nella parte alta del range, ombra inferiore
    lunga (almeno 2x il corpo), ombra superiore minima o assente.
    Segnale di POTENZIALE INVERSIONE RIALZISTA, valido solo se appare
    dopo un trend ribassista (altrimenti la stessa forma si chiama
    "Hanging Man" ed ha un'interpretazione opposta, vedi detect_hanging_man).
    """
    body = _body_size(df)
    candle_range = _candle_range(df)
    lower_shadow = _lower_shadow(df)
    upper_shadow = _upper_shadow(df)

    # Evitiamo divisioni per zero quando il range è nullo (candela con
    # high == low, caso raro ma possibile su asset a bassissima
    # liquidità): in quel caso il pattern non è ben definito, quindi
    # lo escludiamo esplicitamente invece di propagare NaN/inf.
    safe_range = candle_range.replace(0, pd.NA)
    safe_body = body.replace(0, pd.NA)

    shape_match = (
        (body / safe_range <= body_to_range_max)
        & (lower_shadow / safe_body >= lower_shadow_to_body_min)
        & (upper_shadow / safe_body <= upper_shadow_to_body_max)
    ).fillna(False)

    if require_downtrend:
        return shape_match & _is_downtrend(df, trend_lookback).fillna(False)
    return shape_match


def detect_hanging_man(
    df: pd.DataFrame,
    body_to_range_max: float = 0.3,
    lower_shadow_to_body_min: float = 2.0,
    upper_shadow_to_body_max: float = 0.3,
    trend_lookback: int = 3,
) -> pd.Series:
    """
    Hanging Man: geometricamente identico all'Hammer, ma appare dopo
    un trend RIALZISTA: segnale di POTENZIALE INVERSIONE RIBASSISTA
    (il significato è opposto, nonostante la forma sia la stessa).
    """
    body = _body_size(df)
    candle_range = _candle_range(df)
    lower_shadow = _lower_shadow(df)
    upper_shadow = _upper_shadow(df)

    safe_range = candle_range.replace(0, pd.NA)
    safe_body = body.replace(0, pd.NA)

    shape_match = (
        (body / safe_range <= body_to_range_max)
        & (lower_shadow / safe_body >= lower_shadow_to_body_min)
        & (upper_shadow / safe_body <= upper_shadow_to_body_max)
    ).fillna(False)

    return shape_match & _is_uptrend(df, trend_lookback).fillna(False)


def detect_inverted_hammer(
    df: pd.DataFrame,
    body_to_range_max: float = 0.3,
    upper_shadow_to_body_min: float = 2.0,
    lower_shadow_to_body_max: float = 0.3,
    require_downtrend: bool = True,
    trend_lookback: int = 3,
) -> pd.Series:
    """
    Inverted Hammer: corpo piccolo nella parte bassa del range, ombra
    superiore lunga, ombra inferiore minima. Segnale di POTENZIALE
    INVERSIONE RIALZISTA, dopo un trend ribassista. Geometricamente
    identico alla Shooting Star, che invece appare in trend rialzista
    (non implementata separatamente in questa prima versione: usare
    require_downtrend=False per ottenere il pattern "grezzo" e
    applicare un proprio controllo di trend se serve distinguerli).
    """
    body = _body_size(df)
    candle_range = _candle_range(df)
    upper_shadow = _upper_shadow(df)
    lower_shadow = _lower_shadow(df)

    safe_range = candle_range.replace(0, pd.NA)
    safe_body = body.replace(0, pd.NA)

    shape_match = (
        (body / safe_range <= body_to_range_max)
        & (upper_shadow / safe_body >= upper_shadow_to_body_min)
        & (lower_shadow / safe_body <= lower_shadow_to_body_max)
    ).fillna(False)

    if require_downtrend:
        return shape_match & _is_downtrend(df, trend_lookback).fillna(False)
    return shape_match


def detect_doji(
    df: pd.DataFrame,
    body_to_range_max: float = 0.05,
) -> pd.Series:
    """
    Doji: corpo estremamente piccolo rispetto al range (apertura e
    chiusura quasi identiche), a indicare indecisione del mercato. Non
    richiede un trend precedente: è un segnale di "incertezza", non di
    direzione specifica.
    """
    body = _body_size(df)
    candle_range = _candle_range(df)

    safe_range = candle_range.replace(0, pd.NA)

    return (body / safe_range <= body_to_range_max).fillna(False)


# ---------------------------------------------------------------------------
# Pattern multi-candela
# ---------------------------------------------------------------------------

def detect_bullish_engulfing(df: pd.DataFrame) -> pd.Series:
    """
    Bullish Engulfing (2 candele): la prima è ribassista, la seconda è
    rialzista e il suo corpo "avvolge" completamente il corpo della
    prima (apre sotto la chiusura precedente, chiude sopra l'apertura
    precedente). Segnale di POTENZIALE INVERSIONE RIALZISTA.
    """
    prev_bearish = _is_bearish(df).shift(1).fillna(False)
    curr_bullish = _is_bullish(df)

    engulfs = (df["open"] <= df["close"].shift(1)) & (df["close"] >= df["open"].shift(1))

    return (prev_bearish & curr_bullish & engulfs).fillna(False)


def detect_bearish_engulfing(df: pd.DataFrame) -> pd.Series:
    """
    Bearish Engulfing (2 candele): la prima è rialzista, la seconda è
    ribassista e il suo corpo avvolge completamente quello della prima.
    Segnale di POTENZIALE INVERSIONE RIBASSISTA.
    """
    prev_bullish = _is_bullish(df).shift(1).fillna(False)
    curr_bearish = _is_bearish(df)

    engulfs = (df["open"] >= df["close"].shift(1)) & (df["close"] <= df["open"].shift(1))

    return (prev_bullish & curr_bearish & engulfs).fillna(False)


def detect_morning_star(
    df: pd.DataFrame,
    first_body_min_ratio: float = 0.5,
    middle_body_max_ratio: float = 0.3,
    third_body_min_ratio: float = 0.5,
) -> pd.Series:
    """
    Morning Star (3 candele): prima candela ribassista con corpo ampio,
    seconda candela con corpo piccolo (indecisione, spesso un gap sotto
    la prima), terza candela rialzista con corpo ampio che richiude
    buona parte del gap della prima. Segnale di POTENZIALE INVERSIONE
    RIALZISTA dopo un trend ribassista.

    Le soglie *_ratio sono espresse come frazione del range (high-low)
    di ciascuna candela: un corpo "ampio" è almeno first_body_min_ratio
    del proprio range, un corpo "piccolo" è al massimo
    middle_body_max_ratio del proprio range.
    """
    body = _body_size(df)
    candle_range = _candle_range(df)
    safe_range = candle_range.replace(0, pd.NA)
    body_ratio = (body / safe_range).fillna(0)

    first_bearish = _is_bearish(df).shift(2).fillna(False)
    first_large_body = (body_ratio.shift(2) >= first_body_min_ratio).fillna(False)

    middle_small_body = (body_ratio.shift(1) <= middle_body_max_ratio).fillna(False)
    # Il corpo della candela centrale deve restare sotto il corpo
    # della prima candela (gap verso il basso), condizione tipica
    # della formazione "a stella".
    middle_below_first = (
        df[["open", "close"]].max(axis=1).shift(1) <= df[["open", "close"]].min(axis=1).shift(2)
    ).fillna(False)

    third_bullish = _is_bullish(df)
    third_large_body = (body_ratio >= third_body_min_ratio).fillna(False)
    # La terza candela deve richiudere ben dentro il corpo della prima
    # (recupero significativo, non solo un piccolo rimbalzo).
    third_closes_into_first_body = (
        df["close"] >= (df["open"].shift(2) + df["close"].shift(2)) / 2
    ).fillna(False)

    return (
        first_bearish & first_large_body
        & middle_small_body & middle_below_first
        & third_bullish & third_large_body & third_closes_into_first_body
    )


def detect_evening_star(
    df: pd.DataFrame,
    first_body_min_ratio: float = 0.5,
    middle_body_max_ratio: float = 0.3,
    third_body_min_ratio: float = 0.5,
) -> pd.Series:
    """
    Evening Star (3 candele): simmetrica alla Morning Star. Prima
    candela rialzista con corpo ampio, seconda con corpo piccolo (gap
    verso l'alto), terza ribassista con corpo ampio che richiude buona
    parte del guadagno della prima. Segnale di POTENZIALE INVERSIONE
    RIBASSISTA dopo un trend rialzista.
    """
    body = _body_size(df)
    candle_range = _candle_range(df)
    safe_range = candle_range.replace(0, pd.NA)
    body_ratio = (body / safe_range).fillna(0)

    first_bullish = _is_bullish(df).shift(2).fillna(False)
    first_large_body = (body_ratio.shift(2) >= first_body_min_ratio).fillna(False)

    middle_small_body = (body_ratio.shift(1) <= middle_body_max_ratio).fillna(False)
    middle_above_first = (
        df[["open", "close"]].min(axis=1).shift(1) >= df[["open", "close"]].max(axis=1).shift(2)
    ).fillna(False)

    third_bearish = _is_bearish(df)
    third_large_body = (body_ratio >= third_body_min_ratio).fillna(False)
    third_closes_into_first_body = (
        df["close"] <= (df["open"].shift(2) + df["close"].shift(2)) / 2
    ).fillna(False)

    return (
        first_bullish & first_large_body
        & middle_small_body & middle_above_first
        & third_bearish & third_large_body & third_closes_into_first_body
    )


def detect_shooting_star(
    df: pd.DataFrame,
    body_to_range_max: float = 0.3,
    upper_shadow_to_body_min: float = 2.0,
    lower_shadow_to_body_max: float = 0.3,
    trend_lookback: int = 3,
) -> pd.Series:
    """
    Shooting Star: geometricamente identica all'Inverted Hammer (corpo
    piccolo in basso, ombra superiore lunga), ma appare dopo un trend
    RIALZISTA: segnale di POTENZIALE INVERSIONE RIBASSISTA (significato
    opposto all'Inverted Hammer, nonostante la forma identica — stessa
    relazione che esiste tra Hammer e Hanging Man).
    """
    body = _body_size(df)
    candle_range = _candle_range(df)
    upper_shadow = _upper_shadow(df)
    lower_shadow = _lower_shadow(df)

    safe_range = candle_range.replace(0, pd.NA)
    safe_body = body.replace(0, pd.NA)

    shape_match = (
        (body / safe_range <= body_to_range_max)
        & (upper_shadow / safe_body >= upper_shadow_to_body_min)
        & (lower_shadow / safe_body <= lower_shadow_to_body_max)
    ).fillna(False)

    return shape_match & _is_uptrend(df, trend_lookback).fillna(False)


def detect_piercing_line(
    df: pd.DataFrame,
    first_body_min_ratio: float = 0.5,
    second_body_min_ratio: float = 0.5,
) -> pd.Series:
    """
    Piercing Line (2 candele): versione "meno estrema" del Bullish
    Engulfing. Prima candela ribassista con corpo ampio, seconda
    candela rialzista con corpo ampio che apre SOTTO il minimo della
    prima (gap down) ma chiude DENTRO il corpo della prima, superando
    il suo punto medio (senza però superarne l'apertura, a differenza
    dell'Engulfing che invece la supera). Segnale di POTENZIALE
    INVERSIONE RIALZISTA, generalmente considerato più frequente ma
    meno "forte" del Bullish Engulfing.
    """
    body = _body_size(df)
    candle_range = _candle_range(df)
    safe_range = candle_range.replace(0, pd.NA)
    body_ratio = (body / safe_range).fillna(0)

    first_bearish = _is_bearish(df).shift(1).fillna(False)
    first_large_body = (body_ratio.shift(1) >= first_body_min_ratio).fillna(False)

    second_bullish = _is_bullish(df)
    second_large_body = (body_ratio >= second_body_min_ratio).fillna(False)

    opens_below_prior_low = (df["open"] < df["low"].shift(1)).fillna(False)

    first_midpoint = (df["open"].shift(1) + df["close"].shift(1)) / 2
    closes_above_midpoint = (df["close"] > first_midpoint).fillna(False)
    # Non deve diventare un Engulfing: la chiusura resta sotto
    # l'apertura della prima candela (altrimenti il pattern sarebbe
    # un Bullish Engulfing, non un Piercing Line).
    closes_below_first_open = (df["close"] < df["open"].shift(1)).fillna(False)

    return (
        first_bearish & first_large_body
        & second_bullish & second_large_body
        & opens_below_prior_low & closes_above_midpoint & closes_below_first_open
    )


def detect_dark_cloud_cover(
    df: pd.DataFrame,
    first_body_min_ratio: float = 0.5,
    second_body_min_ratio: float = 0.5,
) -> pd.Series:
    """
    Dark Cloud Cover (2 candele): simmetrica al Piercing Line. Prima
    candela rialzista con corpo ampio, seconda ribassista con corpo
    ampio che apre SOPRA il massimo della prima (gap up) ma chiude
    dentro il corpo della prima, sotto il suo punto medio (senza
    superarne l'apertura). Segnale di POTENZIALE INVERSIONE RIBASSISTA.
    """
    body = _body_size(df)
    candle_range = _candle_range(df)
    safe_range = candle_range.replace(0, pd.NA)
    body_ratio = (body / safe_range).fillna(0)

    first_bullish = _is_bullish(df).shift(1).fillna(False)
    first_large_body = (body_ratio.shift(1) >= first_body_min_ratio).fillna(False)

    second_bearish = _is_bearish(df)
    second_large_body = (body_ratio >= second_body_min_ratio).fillna(False)

    opens_above_prior_high = (df["open"] > df["high"].shift(1)).fillna(False)

    first_midpoint = (df["open"].shift(1) + df["close"].shift(1)) / 2
    closes_below_midpoint = (df["close"] < first_midpoint).fillna(False)
    closes_above_first_open = (df["close"] > df["open"].shift(1)).fillna(False)

    return (
        first_bullish & first_large_body
        & second_bearish & second_large_body
        & opens_above_prior_high & closes_below_midpoint & closes_above_first_open
    )


def detect_three_white_soldiers(
    df: pd.DataFrame,
    min_body_ratio: float = 0.5,
    max_shadow_ratio: float = 0.3,
) -> pd.Series:
    """
    Three White Soldiers (3 candele): tre candele rialziste consecutive,
    ognuna con corpo ampio (poca ombra), ognuna che apre dentro il
    corpo della precedente e chiude a un livello più alto della
    precedente. Pattern di CONTINUAZIONE RIALZISTA (non di inversione
    come la maggior parte dei pattern precedenti), tipicamente letto
    come confermativo di un trend già in atto o nascente.
    """
    body = _body_size(df)
    candle_range = _candle_range(df)
    safe_range = candle_range.replace(0, pd.NA)
    body_ratio = (body / safe_range).fillna(0)
    upper_shadow_ratio = (_upper_shadow(df) / safe_range).fillna(0)

    def _is_strong_bullish_at(shift_amount: int) -> pd.Series:
        return (
            _is_bullish(df).shift(shift_amount).fillna(False)
            & (body_ratio.shift(shift_amount) >= min_body_ratio).fillna(False)
            & (upper_shadow_ratio.shift(shift_amount) <= max_shadow_ratio).fillna(False)
        )

    first_strong = _is_strong_bullish_at(2)
    second_strong = _is_strong_bullish_at(1)
    third_strong = _is_strong_bullish_at(0)

    second_opens_within_first_body = (
        (df["open"].shift(1) > df["open"].shift(2)) & (df["open"].shift(1) < df["close"].shift(2))
    ).fillna(False)
    third_opens_within_second_body = (
        (df["open"] > df["open"].shift(1)) & (df["open"] < df["close"].shift(1))
    ).fillna(False)

    closes_progressively_higher = (
        (df["close"].shift(1) > df["close"].shift(2)) & (df["close"] > df["close"].shift(1))
    ).fillna(False)

    return (
        first_strong & second_strong & third_strong
        & second_opens_within_first_body & third_opens_within_second_body
        & closes_progressively_higher
    )


def detect_three_black_crows(
    df: pd.DataFrame,
    min_body_ratio: float = 0.5,
    max_shadow_ratio: float = 0.3,
) -> pd.Series:
    """
    Three Black Crows (3 candele): simmetrico ai Three White Soldiers.
    Tre candele ribassiste consecutive con corpo ampio, ognuna che apre
    dentro il corpo della precedente e chiude più in basso. Pattern di
    CONTINUAZIONE RIBASSISTA.
    """
    body = _body_size(df)
    candle_range = _candle_range(df)
    safe_range = candle_range.replace(0, pd.NA)
    body_ratio = (body / safe_range).fillna(0)
    lower_shadow_ratio = (_lower_shadow(df) / safe_range).fillna(0)

    def _is_strong_bearish_at(shift_amount: int) -> pd.Series:
        return (
            _is_bearish(df).shift(shift_amount).fillna(False)
            & (body_ratio.shift(shift_amount) >= min_body_ratio).fillna(False)
            & (lower_shadow_ratio.shift(shift_amount) <= max_shadow_ratio).fillna(False)
        )

    first_strong = _is_strong_bearish_at(2)
    second_strong = _is_strong_bearish_at(1)
    third_strong = _is_strong_bearish_at(0)

    second_opens_within_first_body = (
        (df["open"].shift(1) < df["open"].shift(2)) & (df["open"].shift(1) > df["close"].shift(2))
    ).fillna(False)
    third_opens_within_second_body = (
        (df["open"] < df["open"].shift(1)) & (df["open"] > df["close"].shift(1))
    ).fillna(False)

    closes_progressively_lower = (
        (df["close"].shift(1) < df["close"].shift(2)) & (df["close"] < df["close"].shift(1))
    ).fillna(False)

    return (
        first_strong & second_strong & third_strong
        & second_opens_within_first_body & third_opens_within_second_body
        & closes_progressively_lower
    )


# ---------------------------------------------------------------------------
# Registro dei pattern disponibili
# ---------------------------------------------------------------------------

# Ogni voce: (chiave, etichetta leggibile, funzione di rilevamento,
# direzione attesa: "bullish" o "bearish" o "neutral" per i pattern di
# sola indecisione come il Doji). La direzione attesa viene usata dal
# motore di valutazione (pattern_backtester.py) per sapere in quale
# verso considerare "successo" un movimento successivo.
PATTERN_REGISTRY = [
    ("hammer", "Hammer", detect_hammer, "bullish"),
    ("hanging_man", "Hanging Man", detect_hanging_man, "bearish"),
    ("inverted_hammer", "Inverted Hammer", detect_inverted_hammer, "bullish"),
    ("shooting_star", "Shooting Star", detect_shooting_star, "bearish"),
    ("doji", "Doji", detect_doji, "neutral"),
    ("bullish_engulfing", "Bullish Engulfing", detect_bullish_engulfing, "bullish"),
    ("bearish_engulfing", "Bearish Engulfing", detect_bearish_engulfing, "bearish"),
    ("piercing_line", "Piercing Line", detect_piercing_line, "bullish"),
    ("dark_cloud_cover", "Dark Cloud Cover", detect_dark_cloud_cover, "bearish"),
    ("morning_star", "Morning Star", detect_morning_star, "bullish"),
    ("evening_star", "Evening Star", detect_evening_star, "bearish"),
    ("three_white_soldiers", "Three White Soldiers", detect_three_white_soldiers, "bullish"),
    ("three_black_crows", "Three Black Crows", detect_three_black_crows, "bearish"),
]
