"""
backtest_worker.py
--------------------
Esegue il backtest in background (QThread) per non bloccare la UI:
su dataset grandi con molte candele il backtest può richiedere
qualche secondo.
"""

import logging
from dataclasses import dataclass
from typing import Dict, Any, List, Optional

from PySide6.QtCore import QObject, QThread, Signal

from core.market_data_store import load_candles_df
from core.feature_engineering import build_features, build_classification_label, drop_rows_with_missing_features
from core.context_features import build_context_features
from core.backtester import run_backtest, BacktestResult
from core.model_store import load_model

logger = logging.getLogger("cryptotrader.backtest_worker")

DEFAULT_FEATURE_COLUMNS = [
    "return_1", "return_3", "return_5", "return_10", "return_20",
    "body_ratio", "upper_shadow_ratio", "lower_shadow_ratio", "close_position_in_range",
    "close_to_sma_pct", "close_to_ema_pct", "rsi", "macd_histogram_norm",
    "bollinger_position", "bollinger_width_pct",
    "relative_volume", "volume_trend_pct",
    "hour_sin", "hour_cos", "day_of_week",
    "trend_slope_short", "trend_slope_long", "trend_alignment",
    "dist_to_local_support_pct", "dist_to_local_resistance_pct", "position_in_local_range",
    "atr_pct", "atr_ratio",
    "weekly_range_position", "weekly_range_width_pct",
]


@dataclass
class BacktestRequest:
    symbol: str
    timeframe: str
    strategy: Dict[str, Any]
    initial_capital: float
    commission_pct_per_side: float


@dataclass
class BacktestOutcome:
    success: bool
    message: str
    result: Optional[BacktestResult] = None
    n_candles: int = 0


class _BacktestWorker(QObject):

    finished = Signal(object)  # BacktestOutcome

    def __init__(self, request: BacktestRequest):
        super().__init__()
        self._request = request

    def run(self):
        req = self._request
        try:
            df = load_candles_df(req.symbol, req.timeframe)
            if df is None or df.empty:
                self.finished.emit(BacktestOutcome(
                    success=False,
                    message=f"Nessun dato per {req.symbol} {req.timeframe}. Scaricalo prima dalla pagina 'Dati Storici'.",
                ))
                return

            df = build_features(df)
            df = build_context_features(df)

            # Carica il modello se la strategia lo richiede
            loaded_model = None
            model_feature_cols: List[str] = []
            model_cfg = req.strategy.get("entry", {}).get("model", {})
            if model_cfg.get("enabled") and model_cfg.get("model_id"):
                loaded_model = load_model(model_cfg["model_id"])
                if loaded_model is None:
                    self.finished.emit(BacktestOutcome(
                        success=False,
                        message=f"Modello {model_cfg['model_id']} non trovato su disco.",
                    ))
                    return
                model_feature_cols = DEFAULT_FEATURE_COLUMNS

            result = run_backtest(
                df=df,
                strategy=req.strategy,
                initial_capital=req.initial_capital,
                commission_pct_per_side=req.commission_pct_per_side,
                loaded_model=loaded_model,
                model_feature_columns=model_feature_cols,
                start_idx=0,
            )

            self.finished.emit(BacktestOutcome(
                success=True,
                message=f"Backtest completato: {result.n_trades} trade su {len(df)} candele.",
                result=result,
                n_candles=len(df),
            ))

        except Exception as exc:
            logger.exception("Errore durante il backtest")
            self.finished.emit(BacktestOutcome(
                success=False,
                message=f"Errore: {type(exc).__name__} — {exc}",
            ))


class BacktestController(QObject):

    finished = Signal(object)  # BacktestOutcome

    def __init__(self, request: BacktestRequest, parent=None):
        super().__init__(parent)
        self._thread = QThread()
        self._worker = _BacktestWorker(request)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.finished.connect(self._on_finished)

    def start(self):
        self._thread.start()

    def _on_finished(self, outcome):
        self.finished.emit(outcome)
        self._thread.quit()
        self._thread.wait()
