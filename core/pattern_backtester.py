"""
pattern_backtester.py
------------------------
Valutazione statistica onesta dei pattern di candele: per ogni
pattern riconosciuto (vedi candle_patterns.py), misura cosa è successo
al prezzo nelle N candele successive alla sua apparizione, e aggrega
i risultati in statistiche leggibili (numero di occorrenze, % di
"successo", rendimento medio, ecc.), insieme a un intervallo di
confidenza sulla percentuale di successo.

Questo NON è un backtest di una strategia di trading (niente costi di
transazione, niente position sizing, niente gestione del rischio):
è un esperimento di validazione per capire se un pattern ha un minimo
di segnale statistico, prima di considerare se costruirci sopra
qualcosa di operativo. Va letto con questo spirito.

"Successo" è definito in base alla direzione attesa del pattern
(vedi PATTERN_REGISTRY in candle_patterns.py): per un pattern bullish,
successo = il prezzo è salito di almeno una soglia minima entro
l'orizzonte indicato; per un pattern bearish, il contrario. Per i
pattern "neutral" (es. Doji) misuriamo solo la distribuzione del
movimento successivo, senza un concetto di successo/fallimento (la
loro natura è segnalare incertezza, non una direzione).

SULL'INTERVALLO DI CONFIDENZA: usiamo il metodo di Wilson (score
interval) invece dell'intervallo normale approssimato (Wald), perché
quest'ultimo è notoriamente poco accurato quando le occorrenze sono
poche o la proporzione è vicina a 0 o 1 — esattamente la situazione
più comune in questo tipo di analisi, dove molti pattern hanno solo
qualche decina di occorrenze. Wilson resta accurato anche con campioni
piccoli ed è lo standard raccomandato in statistica per questo motivo.
"""

import math
from dataclasses import dataclass
from typing import List, Optional

import pandas as pd

from core.candle_patterns import PATTERN_REGISTRY


def wilson_confidence_interval(successes: int, total: int, confidence: float = 0.95):
    """
    Calcola l'intervallo di confidenza di Wilson per una proporzione
    (successes/total), al livello di confidenza indicato (default 95%).

    Restituisce una tupla (lower_bound, upper_bound), entrambi in [0, 1].
    Se total == 0, restituisce (0.0, 1.0) (massima incertezza possibile,
    invece di una divisione per zero).

    Riferimento: Wilson, E. B. (1927). "Probable inference, the law of
    succession, and statistical inference". È il metodo raccomandato da
    riferimenti statistici standard (es. Agresti & Coull) per intervalli
    di confidenza su proporzioni binomiali, specialmente con n piccolo.
    """
    if total == 0:
        return 0.0, 1.0

    # z = quantile della normale standard per il livello di confidenza
    # richiesto. Per 95% (il caso che useremo quasi sempre), z=1.96.
    # Per altri livelli comuni, usiamo valori tabulati standard invece
    # di dipendere da scipy (dipendenza che vogliamo evitare se non
    # strettamente necessaria).
    z_table = {0.90: 1.645, 0.95: 1.96, 0.99: 2.576}
    z = z_table.get(confidence, 1.96)

    p_hat = successes / total
    n = total
    denominator = 1 + (z ** 2) / n
    center = (p_hat + (z ** 2) / (2 * n)) / denominator
    margin = (z * math.sqrt((p_hat * (1 - p_hat) / n) + (z ** 2) / (4 * n ** 2))) / denominator

    lower_bound = max(0.0, center - margin)
    upper_bound = min(1.0, center + margin)

    return lower_bound, upper_bound


@dataclass
class PatternEvaluationResult:
    """Risultato aggregato della valutazione di un singolo pattern su
    un dataset, per un dato orizzonte di valutazione."""
    pattern_key: str
    pattern_label: str
    direction: str  # "bullish", "bearish", "neutral"
    occurrences: int
    success_rate: Optional[float]  # None per i pattern "neutral"
    success_rate_ci_lower: Optional[float]  # estremo inferiore IC 95%, None per "neutral"
    success_rate_ci_upper: Optional[float]  # estremo superiore IC 95%, None per "neutral"
    average_return_pct: float
    median_return_pct: float
    best_return_pct: float
    worst_return_pct: float


def _forward_return_pct(close: pd.Series, horizon: int) -> pd.Series:
    """
    Variazione percentuale tra il prezzo di chiusura attuale e quello
    `horizon` candele più avanti. Le ultime `horizon` righe della serie
    risultano NaN (non c'è ancora un "futuro" noto per loro): vengono
    naturalmente escluse dalle aggregazioni successive grazie a come
    pandas gestisce i NaN nelle operazioni statistiche (mean, median,
    ecc. li ignorano di default).
    """
    future_close = close.shift(-horizon)
    return (future_close - close) / close * 100


def _relative_volume(volume: pd.Series, window: int = 20) -> pd.Series:
    """
    Volume di ogni candela diviso per la media mobile del volume nelle
    `window` candele precedenti: un valore di 1.0 significa "volume in
    linea con la norma recente", 2.0 significa "doppio del normale".

    Normalizzare così (invece di una soglia di volume assoluta) è
    necessario perché un volume "alto" per una piccola altcoin è un
    numero completamente diverso da un volume "alto" per BTC: la
    soglia assoluta non sarebbe comparabile tra asset diversi, mentre
    il rapporto relativo lo è.

    Usiamo .shift(1) sulla media mobile per non includere la candela
    corrente nel proprio termine di paragone (altrimenti un singolo
    picco di volume si "diluirebbe" parzialmente nella propria media).
    """
    rolling_avg = volume.rolling(window=window, min_periods=window).mean().shift(1)
    safe_avg = rolling_avg.replace(0, pd.NA)
    return (volume / safe_avg).fillna(pd.NA)


def evaluate_pattern(
    df: pd.DataFrame,
    pattern_key: str,
    horizon: int,
    success_threshold_pct: float = 0.0,
    min_relative_volume: Optional[float] = None,
    max_relative_volume: Optional[float] = None,
    volume_window: int = 20,
    confidence: float = 0.95,
) -> Optional[PatternEvaluationResult]:
    """
    Valuta un singolo pattern (per chiave, vedi PATTERN_REGISTRY) su un
    DataFrame OHLC, con l'orizzonte di valutazione indicato (numero di
    candele successive su cui misurare il movimento).

    success_threshold_pct: soglia minima di movimento (in valore
        assoluto) nella direzione attesa per considerare "riuscita"
        un'occorrenza. Con 0.0 (default), basta che il prezzo si sia
        mosso anche minimamente nella direzione giusta.

    min_relative_volume / max_relative_volume: se indicati, filtrano
        le occorrenze del pattern in base al volume RELATIVO della
        candela (rapporto rispetto alla media mobile del volume delle
        `volume_window` candele precedenti — vedi _relative_volume).
        Es. min_relative_volume=1.5 mantiene solo le occorrenze con
        volume almeno 1.5 volte la norma recente. Utile per rispondere
        alla domanda "questo pattern funziona meglio con volume
        anomalo?": si chiama evaluate_pattern due volte, una con
        min_relative_volume=1.5 e una con max_relative_volume=1.0, e
        si confrontano i risultati.

    confidence: livello di confidenza per l'intervallo di Wilson sulla
        percentuale di successo (default 0.95 = 95%).

    Restituisce None se il pattern non ha mai occorrenze valide nel
    dataset (es. dataset troppo corto, pattern mai presente, o nessuna
    occorrenza rispetta il filtro di volume richiesto), invece di un
    risultato con divisioni per zero.
    """
    pattern_entry = next((p for p in PATTERN_REGISTRY if p[0] == pattern_key), None)
    if pattern_entry is None:
        raise ValueError(f"Pattern non riconosciuto: {pattern_key}")

    _, label, detect_fn, direction = pattern_entry

    pattern_mask = detect_fn(df)
    forward_returns = _forward_return_pct(df["close"], horizon)

    valid_mask = pattern_mask & forward_returns.notna()

    if min_relative_volume is not None or max_relative_volume is not None:
        relative_volume = _relative_volume(df["volume"], window=volume_window)
        volume_mask = relative_volume.notna()
        if min_relative_volume is not None:
            volume_mask &= relative_volume >= min_relative_volume
        if max_relative_volume is not None:
            volume_mask &= relative_volume <= max_relative_volume
        valid_mask &= volume_mask

    occurrence_returns = forward_returns[valid_mask]

    occurrences = len(occurrence_returns)
    if occurrences == 0:
        return None

    if direction == "bullish":
        successes = int((occurrence_returns >= success_threshold_pct).sum())
        success_rate = successes / occurrences
        ci_lower, ci_upper = wilson_confidence_interval(successes, occurrences, confidence)
    elif direction == "bearish":
        successes = int((occurrence_returns <= -success_threshold_pct).sum())
        success_rate = successes / occurrences
        ci_lower, ci_upper = wilson_confidence_interval(successes, occurrences, confidence)
    else:  # neutral
        success_rate = None
        ci_lower, ci_upper = None, None

    return PatternEvaluationResult(
        pattern_key=pattern_key,
        pattern_label=label,
        direction=direction,
        occurrences=occurrences,
        success_rate=success_rate,
        success_rate_ci_lower=ci_lower,
        success_rate_ci_upper=ci_upper,
        average_return_pct=float(occurrence_returns.mean()),
        median_return_pct=float(occurrence_returns.median()),
        best_return_pct=float(occurrence_returns.max()),
        worst_return_pct=float(occurrence_returns.min()),
    )


def evaluate_all_patterns(
    df: pd.DataFrame,
    horizon: int,
    success_threshold_pct: float = 0.0,
    min_relative_volume: Optional[float] = None,
    max_relative_volume: Optional[float] = None,
    volume_window: int = 20,
    confidence: float = 0.95,
) -> List[PatternEvaluationResult]:
    """
    Valuta tutti i pattern del registro sullo stesso dataset e
    orizzonte, restituendo solo i risultati con almeno un'occorrenza
    (pattern mai apparsi nel dataset, o senza occorrenze che superano
    l'eventuale filtro di volume, vengono omessi dalla lista invece di
    mostrare righe vuote prive di informazione).

    I parametri min_relative_volume/max_relative_volume/volume_window
    sono passati direttamente a evaluate_pattern per ciascun pattern:
    vedi la documentazione di quella funzione per il loro significato.
    """
    results = []
    for pattern_key, _, _, _ in PATTERN_REGISTRY:
        result = evaluate_pattern(
            df, pattern_key, horizon, success_threshold_pct,
            min_relative_volume=min_relative_volume,
            max_relative_volume=max_relative_volume,
            volume_window=volume_window,
            confidence=confidence,
        )
        if result is not None:
            results.append(result)
    return results
