"""
technical_indicators.py
---------------------------
Funzioni pure di calcolo degli indicatori tecnici più comuni: SMA, EMA,
RSI, MACD, Bande di Bollinger.

Tenute separate dal widget grafico (candlestick_chart_widget.py) per
due motivi:
  1. Sono pure funzioni numeriche, senza alcuna dipendenza da Qt o
     pyqtgraph: possono essere testate isolatamente e riutilizzate in
     futuro anche dal motore di strategie/backtesting, che avrà
     bisogno esattamente di questi stessi calcoli.
  2. Tenerle qui evita di appesantire il widget grafico con logica che
     non riguarda il disegno.

Convenzione comune a tutte le funzioni: dove un indicatore non è
ancora calcolabile (tipicamente i primi punti della serie, prima che
la finestra richiesta sia completa), il valore restituito è None,
mantenendo la lista risultato della stessa lunghezza della serie di
ingresso. Questo allinea automaticamente i valori sull'asse X del
grafico, lasciando al chiamante il compito di filtrare i None prima
di passarli a pyqtgraph (vedi _filter_none nel widget).
"""

from typing import List, Optional, NamedTuple


def simple_moving_average(values: List[float], window: int) -> List[Optional[float]]:
    """Media mobile semplice (SMA) su una finestra di `window` periodi."""
    result = []
    for i in range(len(values)):
        if i + 1 < window:
            result.append(None)
        else:
            window_slice = values[i + 1 - window: i + 1]
            result.append(sum(window_slice) / window)
    return result


def exponential_moving_average(values: List[float], window: int) -> List[Optional[float]]:
    """
    Media mobile esponenziale (EMA) su una finestra di `window` periodi.

    Il primo valore EMA disponibile è inizializzato con la SMA della
    stessa finestra (pratica standard), poi si procede con la formula
    esponenziale classica: EMA_t = (valore_t - EMA_(t-1)) * k + EMA_(t-1).
    """
    result = []
    multiplier = 2 / (window + 1)
    ema_prev = None

    for i, value in enumerate(values):
        if i + 1 < window:
            result.append(None)
            continue
        if ema_prev is None:
            ema_prev = sum(values[i + 1 - window: i + 1]) / window
        else:
            ema_prev = (value - ema_prev) * multiplier + ema_prev
        result.append(ema_prev)

    return result


def relative_strength_index(values: List[float], window: int = 14) -> List[Optional[float]]:
    """
    RSI (Relative Strength Index), parametro standard a 14 periodi.

    Calcolato con il metodo di Wilder (la media "smoothed" usata nella
    formulazione originale, non una semplice media aritmetica delle
    variazioni): la media dei guadagni/perdite della prima finestra è
    una media aritmetica semplice, poi si procede con lo smoothing
    esponenziale di Wilder per i punti successivi, che è lo standard
    de facto usato dalla quasi totalità delle piattaforme di trading.

    Restituisce valori nell'intervallo 0-100. Valori sopra 70 sono
    convenzionalmente letti come "ipercomprato", sotto 30 come
    "ipervenduto" — letture di contesto, non segnali operativi diretti.
    """
    result: List[Optional[float]] = [None] * len(values)

    if len(values) < window + 1:
        return result

    gains = []
    losses = []
    for i in range(1, len(values)):
        change = values[i] - values[i - 1]
        gains.append(max(change, 0.0))
        losses.append(max(-change, 0.0))

    avg_gain = sum(gains[:window]) / window
    avg_loss = sum(losses[:window]) / window

    def _rsi_from_averages(avg_gain: float, avg_loss: float) -> float:
        if avg_loss == 0:
            return 100.0
        rs = avg_gain / avg_loss
        return 100 - (100 / (1 + rs))

    result[window] = _rsi_from_averages(avg_gain, avg_loss)

    for i in range(window, len(gains)):
        avg_gain = (avg_gain * (window - 1) + gains[i]) / window
        avg_loss = (avg_loss * (window - 1) + losses[i]) / window
        result[i + 1] = _rsi_from_averages(avg_gain, avg_loss)

    return result


class MacdResult(NamedTuple):
    """
    Risultato del calcolo MACD, con le tre serie standard:
      - macd_line: differenza tra EMA rapida e EMA lenta
      - signal_line: EMA della macd_line (linea di segnale)
      - histogram: differenza tra macd_line e signal_line (istogramma)
    Tutte le liste hanno la stessa lunghezza della serie di ingresso,
    con None nei punti iniziali non ancora calcolabili.
    """
    macd_line: List[Optional[float]]
    signal_line: List[Optional[float]]
    histogram: List[Optional[float]]


def macd(
    values: List[float],
    fast_window: int = 12,
    slow_window: int = 26,
    signal_window: int = 9,
) -> MacdResult:
    """
    MACD (Moving Average Convergence Divergence), parametri standard
    12/26/9.

    La signal_line è la EMA a 9 periodi della macd_line. Per allinearla
    correttamente, calcoliamo la EMA solo sui valori non-None della
    macd_line (che inizia a essere disponibile solo dopo `slow_window`
    periodi), poi rimappiamo il risultato sulle posizioni corrette
    nella serie completa.
    """
    fast_ema = exponential_moving_average(values, fast_window)
    slow_ema = exponential_moving_average(values, slow_window)

    macd_line: List[Optional[float]] = []
    for f, s in zip(fast_ema, slow_ema):
        if f is None or s is None:
            macd_line.append(None)
        else:
            macd_line.append(f - s)

    # Isoliamo la sotto-serie di valori validi della macd_line per
    # calcolare la EMA del segnale, poi la rimappiamo nelle posizioni
    # originali (i primi `slow_window` punti restano None).
    valid_values = [v for v in macd_line if v is not None]
    valid_ema = exponential_moving_average(valid_values, signal_window)

    signal_line: List[Optional[float]] = [None] * len(macd_line)
    valid_index = 0
    for i, v in enumerate(macd_line):
        if v is not None:
            signal_line[i] = valid_ema[valid_index]
            valid_index += 1

    histogram: List[Optional[float]] = []
    for m, sig in zip(macd_line, signal_line):
        if m is None or sig is None:
            histogram.append(None)
        else:
            histogram.append(m - sig)

    return MacdResult(macd_line=macd_line, signal_line=signal_line, histogram=histogram)


class BollingerBandsResult(NamedTuple):
    """
    Bande di Bollinger: banda superiore, media centrale (SMA) e banda
    inferiore. Stessa convenzione di allineamento con None delle altre
    funzioni di questo modulo.
    """
    upper_band: List[Optional[float]]
    middle_band: List[Optional[float]]
    lower_band: List[Optional[float]]


def bollinger_bands(
    values: List[float],
    window: int = 20,
    num_std_dev: float = 2.0,
) -> BollingerBandsResult:
    """
    Bande di Bollinger, parametri standard: finestra 20, 2 deviazioni
    standard. La banda centrale è la SMA della finestra; le bande
    superiore/inferiore sono la SMA ± (num_std_dev * deviazione
    standard della stessa finestra).
    """
    middle_band = simple_moving_average(values, window)

    upper_band: List[Optional[float]] = []
    lower_band: List[Optional[float]] = []

    for i in range(len(values)):
        if i + 1 < window or middle_band[i] is None:
            upper_band.append(None)
            lower_band.append(None)
            continue

        window_slice = values[i + 1 - window: i + 1]
        mean = middle_band[i]
        variance = sum((v - mean) ** 2 for v in window_slice) / window
        std_dev = variance ** 0.5

        upper_band.append(mean + num_std_dev * std_dev)
        lower_band.append(mean - num_std_dev * std_dev)

    return BollingerBandsResult(
        upper_band=upper_band,
        middle_band=middle_band,
        lower_band=lower_band,
    )
