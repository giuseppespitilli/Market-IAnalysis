"""
feature_engineering.py
--------------------------
Trasforma un DataFrame OHLCV grezzo (le stesse colonne usate da
market_data_store: open_time_ms, open, high, low, close, volume) in
un DataFrame di feature numeriche pronte per un modello di machine
learning, più la costruzione della label di classificazione.

Principio guida (per evitare il problema "addestrato a 60k non
funziona a 90k" discusso esplicitamente con l'utente): NESSUNA feature
qui è un prezzo assoluto. Tutte le feature di questo modulo sono
scale-invariant: variazioni percentuali, rapporti, posizioni relative,
z-score — quantità che hanno lo stesso significato indipendentemente
dal livello di prezzo assoluto dell'asset o dal periodo storico.

Organizzazione in famiglie, ognuna con la propria funzione dedicata,
così da poter aggiungere/rimuovere famiglie di feature senza toccare
le altre:
  - add_price_features: variazioni percentuali, posizione relativa a
    bande/medie, geometria della candela
  - add_technical_indicator_features: RSI, MACD, distanza da SMA/EMA
    (riusa core.technical_indicators)
  - add_volume_features: volume relativo, trend del volume
  - add_time_features: ora del giorno, giorno della settimana
  - build_classification_label: costruisce la label a 3 classi
    (su/giù/laterale) per un orizzonte e soglia dati

Ogni funzione riceve un DataFrame e restituisce lo STESSO DataFrame
con nuove colonne aggiunte (non sostituisce le colonne esistenti),
così le trasformazioni si possono concatenare e ispezionare passo per
passo (es. df.head(), df.describe() dopo ogni singola chiamata),
esattamente la disciplina di ispezionabilità discussa con l'utente
per evitare i problemi avuti nel suo software precedente.
"""

from typing import List, Optional

import numpy as np
import pandas as pd

from core.technical_indicators import (
    simple_moving_average,
    exponential_moving_average,
    relative_strength_index,
    macd as compute_macd,
    bollinger_bands as compute_bollinger_bands,
)


# ---------------------------------------------------------------------------
# Famiglia 1: feature di prezzo (tutte scale-invariant)
# ---------------------------------------------------------------------------

def add_price_features(df: pd.DataFrame, return_periods: Optional[List[int]] = None) -> pd.DataFrame:
    """
    Aggiunge feature derivate dal prezzo, tutte espresse come variazioni
    percentuali o rapporti (mai prezzi assoluti):

      - return_{n}: variazione percentuale della chiusura rispetto a
        n candele prima, per ogni n in return_periods
      - body_ratio: ampiezza del corpo della candela / range totale
        (quanto "decisa" è stata la candela)
      - upper_shadow_ratio / lower_shadow_ratio: ampiezza delle ombre
        relative al range totale
      - close_position_in_range: dove si trova la chiusura dentro il
        range high-low della candela (0 = al minimo, 1 = al massimo)
    """
    if return_periods is None:
        return_periods = [1, 3, 5, 10, 20]

    df = df.copy()

    for n in return_periods:
        df[f"return_{n}"] = df["close"].pct_change(periods=n) * 100

    candle_range = df["high"] - df["low"]
    safe_range = candle_range.replace(0, np.nan)

    body = (df["close"] - df["open"]).abs()
    df["body_ratio"] = body / safe_range

    upper_shadow = df["high"] - df[["open", "close"]].max(axis=1)
    lower_shadow = df[["open", "close"]].min(axis=1) - df["low"]
    df["upper_shadow_ratio"] = upper_shadow / safe_range
    df["lower_shadow_ratio"] = lower_shadow / safe_range

    df["close_position_in_range"] = (df["close"] - df["low"]) / safe_range

    return df


# ---------------------------------------------------------------------------
# Famiglia 2: indicatori tecnici (riusa core.technical_indicators)
# ---------------------------------------------------------------------------

def add_technical_indicator_features(
    df: pd.DataFrame,
    sma_window: int = 20,
    ema_window: int = 50,
    rsi_window: int = 14,
    bollinger_window: int = 20,
    bollinger_std: float = 2.0,
) -> pd.DataFrame:
    """
    Aggiunge feature derivate dagli indicatori tecnici già implementati
    in core.technical_indicators, sempre in forma scale-invariant:

      - close_to_sma_pct: distanza percentuale della chiusura dalla SMA
        (non la SMA stessa, che sarebbe un prezzo assoluto)
      - close_to_ema_pct: idem per la EMA
      - rsi: il valore RSI stesso (già 0-100, naturalmente scale-invariant)
      - macd_histogram_norm: istogramma MACD normalizzato dividendo per
        il prezzo di chiusura (il MACD grezzo è in unità di prezzo,
        quindi va normalizzato per essere comparabile tra asset/periodi
        diversi)
      - bollinger_position: dove si trova la chiusura tra le bande
        (0 = banda inferiore, 1 = banda superiore, può uscire da [0,1]
        se il prezzo rompe le bande)
      - bollinger_width_pct: ampiezza delle bande in percentuale del
        prezzo (misura di volatilità relativa)
    """
    df = df.copy()
    close_list = df["close"].tolist()

    sma_values = simple_moving_average(close_list, sma_window)
    ema_values = exponential_moving_average(close_list, ema_window)
    rsi_values = relative_strength_index(close_list, rsi_window)
    macd_result = compute_macd(close_list)
    bollinger_result = compute_bollinger_bands(close_list, bollinger_window, bollinger_std)

    sma_series = pd.Series(sma_values, index=df.index, dtype="float64")
    ema_series = pd.Series(ema_values, index=df.index, dtype="float64")

    df["close_to_sma_pct"] = (df["close"] - sma_series) / sma_series * 100
    df["close_to_ema_pct"] = (df["close"] - ema_series) / ema_series * 100

    df["rsi"] = pd.Series(rsi_values, index=df.index, dtype="float64")

    macd_histogram = pd.Series(macd_result.histogram, index=df.index, dtype="float64")
    df["macd_histogram_norm"] = macd_histogram / df["close"] * 100

    bollinger_upper = pd.Series(bollinger_result.upper_band, index=df.index, dtype="float64")
    bollinger_lower = pd.Series(bollinger_result.lower_band, index=df.index, dtype="float64")
    bollinger_band_width = bollinger_upper - bollinger_lower
    safe_band_width = bollinger_band_width.replace(0, np.nan)

    df["bollinger_position"] = (df["close"] - bollinger_lower) / safe_band_width
    df["bollinger_width_pct"] = bollinger_band_width / df["close"] * 100

    return df


# ---------------------------------------------------------------------------
# Famiglia 3: feature di volume
# ---------------------------------------------------------------------------

def add_volume_features(
    df: pd.DataFrame,
    relative_volume_window: int = 20,
    trend_window: int = 5,
) -> pd.DataFrame:
    """
    Aggiunge feature derivate dal volume, sempre come rapporti (mai il
    volume assoluto, che non è comparabile tra asset diversi):

      - relative_volume: rapporto tra il volume della candela e la
        media mobile delle `relative_volume_window` candele precedenti
        (stessa definizione già usata in pattern_backtester.py, per
        coerenza tra i due moduli)
      - volume_trend_pct: variazione percentuale del volume medio
        recente (`trend_window` candele) rispetto al periodo precedente
        di pari ampiezza, per cogliere se l'attività di scambio sta
        aumentando o diminuendo nel tempo, non solo il suo livello
        istantaneo
    """
    df = df.copy()

    rolling_avg = df["volume"].rolling(window=relative_volume_window, min_periods=relative_volume_window).mean().shift(1)
    safe_avg = rolling_avg.replace(0, np.nan)
    df["relative_volume"] = df["volume"] / safe_avg

    recent_avg = df["volume"].rolling(window=trend_window, min_periods=trend_window).mean()
    prior_avg = recent_avg.shift(trend_window)
    safe_prior_avg = prior_avg.replace(0, np.nan)
    df["volume_trend_pct"] = (recent_avg - prior_avg) / safe_prior_avg * 100

    return df


# ---------------------------------------------------------------------------
# Famiglia 4: feature temporali
# ---------------------------------------------------------------------------

def add_time_features(df: pd.DataFrame, open_time_column: str = "open_time_ms") -> pd.DataFrame:
    """
    Aggiunge feature derivate dal timestamp di apertura della candela:

      - hour_of_day: ora del giorno (0-23, UTC)
      - day_of_week: giorno della settimana (0=lunedì, 6=domenica)
      - hour_sin / hour_cos: codifica ciclica dell'ora del giorno.
        Usiamo seno/coseno invece del numero grezzo perché l'ora 23 e
        l'ora 0 sono "vicine" nella realtà (un'ora di differenza), ma
        nel numero grezzo sono agli estremi opposti della scala (0 vs
        23): un modello che vede solo il numero grezzo non può cogliere
        questa vicinanza, mentre la codifica seno/coseno la preserva
        naturalmente (è la tecnica standard per variabili cicliche).
    """
    df = df.copy()

    timestamps = pd.to_datetime(df[open_time_column], unit="ms", utc=True)

    df["hour_of_day"] = timestamps.dt.hour
    df["day_of_week"] = timestamps.dt.dayofweek

    radians = 2 * np.pi * df["hour_of_day"] / 24
    df["hour_sin"] = np.sin(radians)
    df["hour_cos"] = np.cos(radians)

    return df


# ---------------------------------------------------------------------------
# Costruzione della pipeline completa
# ---------------------------------------------------------------------------

def build_features(
    df: pd.DataFrame,
    return_periods: Optional[List[int]] = None,
    sma_window: int = 20,
    ema_window: int = 50,
    rsi_window: int = 14,
    bollinger_window: int = 20,
    bollinger_std: float = 2.0,
    relative_volume_window: int = 20,
    volume_trend_window: int = 5,
) -> pd.DataFrame:
    """
    Applica in sequenza tutte le famiglie di feature, restituendo un
    unico DataFrame con le colonne OHLCV originali più tutte le nuove
    colonne calcolate.

    Le righe iniziali (dove gli indicatori con finestra più ampia non
    sono ancora calcolabili) conterranno NaN nelle relative colonne:
    è compito del chiamante decidere se e come gestirle (tipicamente,
    scartarle prima di allenare un modello — vedi
    drop_rows_with_missing_features).
    """
    df = add_price_features(df, return_periods=return_periods)
    df = add_technical_indicator_features(
        df, sma_window=sma_window, ema_window=ema_window, rsi_window=rsi_window,
        bollinger_window=bollinger_window, bollinger_std=bollinger_std,
    )
    df = add_volume_features(
        df, relative_volume_window=relative_volume_window, trend_window=volume_trend_window,
    )
    df = add_time_features(df)

    return df


def drop_rows_with_missing_features(df: pd.DataFrame, feature_columns: List[str]) -> pd.DataFrame:
    """
    Rimuove le righe dove almeno una delle feature indicate è NaN
    (tipicamente le prime righe della serie, dove le finestre degli
    indicatori non sono ancora "piene"). Restituisce un nuovo
    DataFrame con indice resettato, per evitare ambiguità su quali
    posizioni originali sono state scartate.
    """
    return df.dropna(subset=feature_columns).reset_index(drop=True)


# ---------------------------------------------------------------------------
# Costruzione della label di classificazione (3 classi)
# ---------------------------------------------------------------------------

LABEL_DOWN = 0
LABEL_FLAT = 1
LABEL_UP = 2

LABEL_NAMES = {LABEL_DOWN: "Giù", LABEL_FLAT: "Laterale", LABEL_UP: "Su"}


def build_classification_label(
    df: pd.DataFrame,
    horizon: int = 5,
    threshold_pct: float = 0.5,
    label_column: str = "label",
) -> pd.DataFrame:
    """
    Costruisce una label di classificazione a 3 classi per ogni riga,
    basata sulla variazione percentuale del prezzo di chiusura tra la
    riga corrente e quella `horizon` candele più avanti:

      - LABEL_UP (2): variazione >= +threshold_pct
      - LABEL_DOWN (0): variazione <= -threshold_pct
      - LABEL_FLAT (1): variazione strettamente compresa tra le due soglie

    Le ultime `horizon` righe del DataFrame non hanno un "futuro" noto:
    la loro label sarà NaN (non un valore arbitrario), e andranno
    scartate prima dell'allenamento (sono comunque le righe più recenti,
    quindi probabilmente quelle più interessanti per un'eventuale
    predizione live — non per l'allenamento, per cui mancano della
    label necessaria a supervisionare il modello).

    horizon e threshold_pct sono parametri liberi: valori diversi
    definiscono problemi di classificazione diversi (orizzonte più
    breve/lungo, soglia più o meno esigente). Vanno scelti e
    confrontati sperimentalmente, non assunti come "quelli giusti".
    """
    df = df.copy()

    future_close = df["close"].shift(-horizon)
    forward_return_pct = (future_close - df["close"]) / df["close"] * 100

    label = pd.Series(np.nan, index=df.index, dtype="float64")
    label[forward_return_pct >= threshold_pct] = LABEL_UP
    label[forward_return_pct <= -threshold_pct] = LABEL_DOWN
    label[(forward_return_pct > -threshold_pct) & (forward_return_pct < threshold_pct)] = LABEL_FLAT

    df[label_column] = label
    df[f"{label_column}_forward_return_pct"] = forward_return_pct

    return df
