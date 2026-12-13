"""
context_features.py
----------------------
Feature di contesto di mercato: trend dominante, supporto/resistenza
locale, regime di volatilita\' (ATR), posizione nel range settimanale.
Stessa interfaccia di feature_engineering.py: ogni funzione aggiunge
colonne al DataFrame, tutte scale-invariant.

Colonne prodotte da build_context_features (10 totali):
  trend_slope_short, trend_slope_long, trend_alignment,
  dist_to_local_support_pct, dist_to_local_resistance_pct,
  position_in_local_range,
  atr_pct, atr_ratio,
  weekly_range_position, weekly_range_width_pct
"""

import numpy as np
import pandas as pd


def add_trend_features(df, short_window=10, long_window=30):
    df = df.copy()
    def slope_norm(series, window):
        result = pd.Series(np.nan, index=series.index, dtype="float64")
        x = np.arange(window, dtype=float)
        xm = x.mean()
        xvar = float(((x - xm) ** 2).sum())
        if xvar == 0:
            return result
        vals = series.values
        for i in range(window - 1, len(vals)):
            y = vals[i - window + 1: i + 1].astype(float)
            if np.any(np.isnan(y)):
                continue
            ym = y.mean()
            if ym == 0:
                continue
            result.iloc[i] = float(((x - xm) * (y - ym)).sum() / xvar) / ym
        return result
    df["trend_slope_short"] = slope_norm(df["close"], short_window)
    df["trend_slope_long"] = slope_norm(df["close"], long_window)
    thr = 1e-6
    ss = np.sign(df["trend_slope_short"].fillna(0))
    ls = np.sign(df["trend_slope_long"].fillna(0))
    both = (df["trend_slope_short"].abs() > thr) & (df["trend_slope_long"].abs() > thr)
    aln = pd.Series(0.0, index=df.index)
    aln[both & (ss == ls)] = 1.0
    aln[both & (ss != ls)] = -1.0
    df["trend_alignment"] = aln
    return df


def add_support_resistance_features(df, window=20):
    df = df.copy()
    loc_min = df["low"].shift(1).rolling(window=window, min_periods=window).min()
    loc_max = df["high"].shift(1).rolling(window=window, min_periods=window).max()
    safe_min = loc_min.replace(0, np.nan)
    rng = (loc_max - loc_min).replace(0, np.nan)
    df["dist_to_local_support_pct"] = (df["close"] - loc_min) / safe_min * 100
    df["dist_to_local_resistance_pct"] = (loc_max - df["close"]) / safe_min * 100
    df["position_in_local_range"] = (df["close"] - loc_min) / rng
    return df


def add_volatility_regime_features(df, atr_window=14, atr_ma_window=50):
    df = df.copy()
    hl = df["high"] - df["low"]
    hcp = (df["high"] - df["close"].shift(1)).abs()
    lcp = (df["low"] - df["close"].shift(1)).abs()
    tr = pd.concat([hl, hcp, lcp], axis=1).max(axis=1)
    atr = tr.rolling(window=atr_window, min_periods=atr_window).mean()
    safe_close = df["close"].replace(0, np.nan)
    df["atr_pct"] = atr / safe_close * 100
    atr_ma = atr.rolling(window=atr_ma_window, min_periods=atr_ma_window).mean()
    df["atr_ratio"] = atr / atr_ma.replace(0, np.nan)
    return df


def add_weekly_range_features(df, weekly_window=168):
    df = df.copy()
    wh = df["high"].shift(1).rolling(window=weekly_window, min_periods=weekly_window).max()
    wl = df["low"].shift(1).rolling(window=weekly_window, min_periods=weekly_window).min()
    rng = (wh - wl).replace(0, np.nan)
    safe_low = wl.replace(0, np.nan)
    df["weekly_range_position"] = (df["close"] - wl) / rng
    df["weekly_range_width_pct"] = rng / safe_low * 100
    return df


def build_context_features(df, trend_short_window=10, trend_long_window=30,
                            support_resistance_window=20, atr_window=14,
                            atr_ma_window=50, weekly_window=168):
    df = add_trend_features(df, trend_short_window, trend_long_window)
    df = add_support_resistance_features(df, support_resistance_window)
    df = add_volatility_regime_features(df, atr_window, atr_ma_window)
    df = add_weekly_range_features(df, weekly_window)
    return df


def classify_trend(trend_slope, flat_threshold=0.0001):
    import pandas as pd
    if pd.isna(trend_slope):
        return "flat"
    if float(trend_slope) > flat_threshold:
        return "up"
    if float(trend_slope) < -flat_threshold:
        return "down"
    return "flat"


def classify_volatility(atr_ratio):
    import pandas as pd
    if pd.isna(atr_ratio):
        return "normal"
    v = float(atr_ratio)
    if v < 0.8:
        return "low"
    if v > 1.3:
        return "high"
    return "normal"


def is_near_support(dist_pct, threshold_pct=1.0):
    import pandas as pd
    if pd.isna(dist_pct):
        return False
    return float(dist_pct) <= threshold_pct


def is_near_resistance(dist_pct, threshold_pct=1.0):
    import pandas as pd
    if pd.isna(dist_pct):
        return False
    return float(dist_pct) <= threshold_pct
