"""
strategy_engine.py
---------------------
Motore di valutazione delle strategie di trading.
Valuta condizioni di ingresso (pattern OR, contesto AND, indicatori AND,
modello AND) e condizioni di uscita (SL, TP, max candele).
"""

import logging
from dataclasses import dataclass
from typing import Dict, Any, List, Optional

import numpy as np
import pandas as pd

from core.candle_patterns import PATTERN_REGISTRY
from core.context_features import (
    classify_trend, classify_volatility,
    is_near_support, is_near_resistance,
)

logger = logging.getLogger("cryptotrader.strategy_engine")
STRATEGY_VERSION = "1.0"


def default_strategy():
    return {
        "name": "Nuova strategia",
        "version": STRATEGY_VERSION,
        "entry": {
            "patterns": [],
            "context": {
                "trend": "any", "near_support": None,
                "near_resistance": None, "volatility": "any", "trend_aligned": None,
            },
            "indicators": {"rsi_max": None, "rsi_min": None, "volume_min_relative": None},
            "model": {"enabled": False, "model_id": None, "required_class": 2, "min_confidence": 0.0},
        },
        "exit": {"stop_loss_pct": 2.0, "take_profit_pct": 4.0, "max_candles": 20},
        "position": {"direction": "long", "risk_per_trade_pct": 1.0},
    }


def _eval_patterns(row, df, idx, patterns):
    if not patterns:
        return True
    pat_map = {k: fn for k, _, fn, _ in PATTERN_REGISTRY}
    df_slice = df.iloc[: idx + 1]
    for key in patterns:
        fn = pat_map.get(key)
        if fn is None:
            continue
        if bool(fn(df_slice).iloc[-1]):
            return True
    return False


def _eval_context(row, ctx):
    trend_req = ctx.get("trend", "any")
    if trend_req and trend_req != "any":
        slope = row.get("trend_slope_short", np.nan)
        if classify_trend(float(slope) if not pd.isna(slope) else np.nan) != trend_req:
            return False
    ns = ctx.get("near_support")
    if ns is not None:
        d = row.get("dist_to_local_support_pct", np.nan)
        if is_near_support(float(d) if not pd.isna(d) else np.nan) != bool(ns):
            return False
    nr = ctx.get("near_resistance")
    if nr is not None:
        d = row.get("dist_to_local_resistance_pct", np.nan)
        if is_near_resistance(float(d) if not pd.isna(d) else np.nan) != bool(nr):
            return False
    vol_req = ctx.get("volatility", "any")
    if vol_req and vol_req != "any":
        ar = row.get("atr_ratio", np.nan)
        if classify_volatility(float(ar) if not pd.isna(ar) else np.nan) != vol_req:
            return False
    ta = ctx.get("trend_aligned")
    if ta is not None:
        aln = row.get("trend_alignment", np.nan)
        if not pd.isna(aln):
            if (float(aln) > 0) != bool(ta):
                return False
    return True


def _eval_indicators(row, ind):
    rmi = ind.get("rsi_min")
    if rmi is not None:
        rsi = row.get("rsi", np.nan)
        if pd.isna(rsi) or float(rsi) < float(rmi):
            return False
    rmx = ind.get("rsi_max")
    if rmx is not None:
        rsi = row.get("rsi", np.nan)
        if pd.isna(rsi) or float(rsi) > float(rmx):
            return False
    vm = ind.get("volume_min_relative")
    if vm is not None:
        rv = row.get("relative_volume", np.nan)
        if pd.isna(rv) or float(rv) < float(vm):
            return False
    return True


def _eval_model(row, mc, model, feature_cols):
    if not mc.get("enabled", False):
        return True
    if model is None:
        return True
    req_class = int(mc.get("required_class", 2))
    min_conf = float(mc.get("min_confidence", 0.0))
    try:
        vals = [float(row.get(c, np.nan)) if not pd.isna(row.get(c, np.nan)) else np.nan
                for c in feature_cols]
        X = np.array(vals).reshape(1, -1)
        if np.any(np.isnan(X)):
            return False
        if min_conf > 0.0 and hasattr(model, "predict_proba"):
            proba = model.predict_proba(X)[0]
            classes = list(model.classes_)
            if req_class not in classes:
                return False
            if proba[classes.index(req_class)] < min_conf:
                return False
        return int(model.predict(X)[0]) == req_class
    except Exception as exc:
        logger.warning("Errore valutazione modello: %s", exc)
        return False


def evaluate_entry(df, idx, strategy, loaded_model=None, model_feature_columns=None):
    entry = strategy.get("entry", {})
    row = df.iloc[idx]
    return (
        _eval_patterns(row, df, idx, entry.get("patterns", []))
        and _eval_context(row, entry.get("context", {}))
        and _eval_indicators(row, entry.get("indicators", {}))
        and _eval_model(row, entry.get("model", {}), loaded_model, model_feature_columns or [])
    )


@dataclass
class ExitSignal:
    should_exit: bool
    reason: str
    pnl_pct: float


def evaluate_exit(entry_price, current_candle, candles_in_position, exit_config, direction="long"):
    sl = float(exit_config.get("stop_loss_pct", 2.0))
    tp = float(exit_config.get("take_profit_pct", 4.0))
    mc = int(exit_config.get("max_candles", 20))
    if direction == "long":
        low_pnl = (float(current_candle["low"]) - entry_price) / entry_price * 100
        high_pnl = (float(current_candle["high"]) - entry_price) / entry_price * 100
        close_pnl = (float(current_candle["close"]) - entry_price) / entry_price * 100
        if low_pnl <= -sl:
            return ExitSignal(True, "stop_loss", -sl)
        if high_pnl >= tp:
            return ExitSignal(True, "take_profit", tp)
        if candles_in_position >= mc:
            return ExitSignal(True, "max_candles", close_pnl)
    return ExitSignal(False, "none", 0.0)


def compute_position_size(capital, entry_price, stop_loss_pct, risk_per_trade_pct):
    if entry_price <= 0 or stop_loss_pct <= 0:
        return 0.0
    cap_risk = capital * risk_per_trade_pct / 100
    loss_unit = entry_price * stop_loss_pct / 100
    return cap_risk / loss_unit if loss_unit > 0 else 0.0


@dataclass
class EntrySignal:
    idx: int
    timestamp_ms: int
    entry_price: float


def generate_entry_signals(df, strategy, loaded_model=None, model_feature_columns=None, start_idx=0):
    signals = []
    for idx in range(start_idx, len(df)):
        if evaluate_entry(df, idx, strategy, loaded_model, model_feature_columns):
            row = df.iloc[idx]
            signals.append(EntrySignal(
                idx=idx,
                timestamp_ms=int(row.get("open_time_ms", 0)),
                entry_price=float(row["close"]),
            ))
    return signals
