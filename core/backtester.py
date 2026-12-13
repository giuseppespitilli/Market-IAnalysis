"""
backtester.py
----------------
Simulazione storica di una strategia di trading su un DataFrame di
candele con feature già calcolate.

PRINCIPI:
  - Trade sequenziali: al massimo una posizione alla volta.
  - Costi di transazione: configurabili, applicati a ingresso e uscita.
  - Prezzi realistici: ingresso alla chiusura della candela del segnale.
    Stop loss verificato sul LOW, take profit sull'HIGH della candela.
  - Nessun partial fill, nessun slippage esplicito oltre alle commissioni.

METRICHE:
  rendimento totale netto, max drawdown, Sharpe ratio,
  n_trade, win rate, profit factor, curva del capitale.
"""

import logging
from dataclasses import dataclass
from typing import Dict, Any, List, Optional

import numpy as np
import pandas as pd

from core.strategy_engine import evaluate_entry, evaluate_exit, compute_position_size

logger = logging.getLogger("cryptotrader.backtester")


@dataclass
class Trade:
    entry_idx: int
    exit_idx: int
    entry_price: float
    exit_price: float
    position_size: float
    pnl_gross_pct: float
    pnl_net_pct: float
    pnl_net_capital: float
    exit_reason: str
    entry_timestamp_ms: int
    exit_timestamp_ms: int


@dataclass
class BacktestResult:
    trades: List[Trade]
    initial_capital: float
    final_capital: float
    total_return_pct: float
    max_drawdown_pct: float
    sharpe_ratio: float
    n_trades: int
    n_wins: int
    n_losses: int
    win_rate: float
    profit_factor: float
    avg_win_pct: float
    avg_loss_pct: float
    capital_curve: List[float]
    commission_pct_per_side: float


def run_backtest(
    df: pd.DataFrame,
    strategy: Dict[str, Any],
    initial_capital: float = 10_000.0,
    commission_pct_per_side: float = 0.1,
    loaded_model: Any = None,
    model_feature_columns: Optional[List[str]] = None,
    start_idx: int = 0,
) -> BacktestResult:
    """
    Simula la strategia sul DataFrame e restituisce le metriche di
    performance.

    df: DataFrame con colonne OHLCV + tutte le feature necessarie
        (build_features + build_context_features già applicate).
    strategy: dizionario nel formato di strategy_engine.default_strategy().
    initial_capital: capitale iniziale in valuta (es. USDT).
    commission_pct_per_side: commissione percentuale per lato (0.1 = 0.1%).
    start_idx: indice da cui iniziare (es. test_start_index per
        backtestare solo sul test set).
    """
    capital = initial_capital
    trades: List[Trade] = []
    capital_curve = [capital]

    exit_config = strategy.get("exit", {})
    position_config = strategy.get("position", {})
    sl_pct = float(exit_config.get("stop_loss_pct", 2.0))
    risk_per_trade_pct = float(position_config.get("risk_per_trade_pct", 1.0))
    direction = position_config.get("direction", "long")

    in_position = False
    entry_price = 0.0
    position_size = 0.0
    entry_idx_current = 0
    candles_in_position = 0

    for idx in range(start_idx, len(df)):
        row = df.iloc[idx]

        if in_position:
            candles_in_position += 1
            exit_signal = evaluate_exit(
                entry_price, row, candles_in_position, exit_config, direction
            )

            if exit_signal.should_exit:
                if exit_signal.reason == "stop_loss":
                    actual_exit_price = entry_price * (1 - sl_pct / 100)
                elif exit_signal.reason == "take_profit":
                    tp_pct = float(exit_config.get("take_profit_pct", 4.0))
                    actual_exit_price = entry_price * (1 + tp_pct / 100)
                else:
                    actual_exit_price = float(row["close"])

                pnl_gross_pct = (actual_exit_price - entry_price) / entry_price * 100
                pnl_net_pct = pnl_gross_pct - commission_pct_per_side * 2

                # PnL in valuta: proporzionale al capitale a rischio
                pnl_net_capital = capital * risk_per_trade_pct / 100 / sl_pct * pnl_net_pct
                capital = max(capital + pnl_net_capital, 0.0)

                trades.append(Trade(
                    entry_idx=entry_idx_current,
                    exit_idx=idx,
                    entry_price=entry_price,
                    exit_price=actual_exit_price,
                    position_size=position_size,
                    pnl_gross_pct=pnl_gross_pct,
                    pnl_net_pct=pnl_net_pct,
                    pnl_net_capital=pnl_net_capital,
                    exit_reason=exit_signal.reason,
                    entry_timestamp_ms=int(df.iloc[entry_idx_current].get("open_time_ms", 0)),
                    exit_timestamp_ms=int(row.get("open_time_ms", 0)),
                ))
                capital_curve.append(capital)
                in_position = False
                candles_in_position = 0

        else:
            if evaluate_entry(df, idx, strategy, loaded_model, model_feature_columns):
                entry_price = float(row["close"])
                position_size = compute_position_size(
                    capital, entry_price, sl_pct, risk_per_trade_pct
                )
                if position_size > 0:
                    in_position = True
                    entry_idx_current = idx
                    candles_in_position = 0

    return _compute_metrics(
        trades, initial_capital, capital, capital_curve, commission_pct_per_side
    )


def _compute_metrics(
    trades: List[Trade],
    initial_capital: float,
    final_capital: float,
    capital_curve: List[float],
    commission_pct_per_side: float,
) -> BacktestResult:

    n_trades = len(trades)
    total_return_pct = (final_capital - initial_capital) / initial_capital * 100

    max_drawdown_pct = 0.0
    peak = initial_capital
    for value in capital_curve:
        if value > peak:
            peak = value
        if peak > 0:
            dd = (peak - value) / peak * 100
            max_drawdown_pct = max(max_drawdown_pct, dd)

    wins = [t for t in trades if t.pnl_net_pct > 0]
    losses = [t for t in trades if t.pnl_net_pct <= 0]
    n_wins = len(wins)
    n_losses = len(losses)
    win_rate = n_wins / n_trades if n_trades > 0 else 0.0

    total_gain = sum(t.pnl_net_pct for t in wins)
    total_loss = abs(sum(t.pnl_net_pct for t in losses))
    profit_factor = (
        total_gain / total_loss if total_loss > 0
        else (float("inf") if total_gain > 0 else 0.0)
    )

    avg_win_pct = total_gain / n_wins if n_wins > 0 else 0.0
    avg_loss_pct = -(total_loss / n_losses) if n_losses > 0 else 0.0

    sharpe_ratio = 0.0
    if n_trades >= 2:
        rets = np.array([t.pnl_net_pct for t in trades])
        std = float(rets.std())
        if std > 0:
            sharpe_ratio = float(rets.mean() / std * np.sqrt(n_trades))

    return BacktestResult(
        trades=trades,
        initial_capital=initial_capital,
        final_capital=final_capital,
        total_return_pct=total_return_pct,
        max_drawdown_pct=max_drawdown_pct,
        sharpe_ratio=sharpe_ratio,
        n_trades=n_trades,
        n_wins=n_wins,
        n_losses=n_losses,
        win_rate=win_rate,
        profit_factor=profit_factor,
        avg_win_pct=avg_win_pct,
        avg_loss_pct=avg_loss_pct,
        capital_curve=capital_curve,
        commission_pct_per_side=commission_pct_per_side,
    )
