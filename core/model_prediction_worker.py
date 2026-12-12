"""
model_prediction_worker.py
------------------------------
Esegue le previsioni di un modello già allenato (caricato da disco)
su un dataset OHLCV, restituendo le predizioni e le etichette reali
necessarie per la visualizzazione nel PredictionChartWidget.
"""

import logging
from dataclasses import dataclass
from typing import List, Optional

from PySide6.QtCore import QObject, QThread, Signal

from core.market_data_store import load_candles_df
from core.model_store import load_model, ModelMetadata
from core.feature_engineering import (
    build_features,
    build_classification_label,
    drop_rows_with_missing_features,
)
from core.model_training import split_train_test_temporal
from core.market_data_client import Candle

logger = logging.getLogger("cryptotrader.model_prediction_worker")


@dataclass
class PredictionResult:
    success: bool
    message: str
    candles: Optional[List[Candle]] = None
    predictions: Optional[List[int]] = None
    true_labels: Optional[List[int]] = None
    test_start_index: int = 0
    test_accuracy: Optional[float] = None


class _PredictionWorker(QObject):

    finished = Signal(object)  # PredictionResult

    def __init__(self, metadata: ModelMetadata):
        super().__init__()
        self._metadata = metadata

    def run(self):
        meta = self._metadata

        try:
            model = load_model(meta.model_id)
            if model is None:
                self.finished.emit(PredictionResult(
                    success=False,
                    message=f"File del modello non trovato per {meta.model_id}.",
                ))
                return

            df = load_candles_df(meta.symbol, meta.timeframe)
            if df is None or df.empty:
                self.finished.emit(PredictionResult(
                    success=False,
                    message=f"Nessun dato disponibile per {meta.symbol} {meta.timeframe}.",
                ))
                return

            df_features = build_features(df)
            df_labeled = build_classification_label(
                df_features, horizon=meta.horizon, threshold_pct=meta.threshold_pct,
            )

            required_columns = meta.feature_columns + ["label"]
            df_clean = drop_rows_with_missing_features(df_labeled, required_columns)

            split = split_train_test_temporal(
                df_clean, feature_columns=meta.feature_columns,
                label_column="label", train_fraction=meta.train_fraction,
            )

            predictions = model.predict(split.X_test).tolist()
            true_labels = split.y_test.tolist()

            correct = sum(int(p) == int(t) for p, t in zip(predictions, true_labels))
            accuracy = correct / len(predictions) if predictions else 0.0

            candles = [
                Candle(
                    open_time_ms=int(row["open_time_ms"]),
                    open=float(row["open"]),
                    high=float(row["high"]),
                    low=float(row["low"]),
                    close=float(row["close"]),
                    volume=float(row["volume"]),
                )
                for _, row in df_clean.iterrows()
            ]

            self.finished.emit(PredictionResult(
                success=True,
                message=f"Previsioni calcolate su {len(predictions)} candele del test set.",
                candles=candles,
                predictions=[int(p) for p in predictions],
                true_labels=[int(t) for t in true_labels],
                test_start_index=split.test_start_index,
                test_accuracy=accuracy,
            ))

        except Exception as exc:
            logger.exception("Errore durante il calcolo delle previsioni")
            self.finished.emit(PredictionResult(
                success=False,
                message=f"Errore: {type(exc).__name__} — {exc}",
            ))


class ModelPredictionController(QObject):

    finished = Signal(object)  # PredictionResult

    def __init__(self, metadata: ModelMetadata, parent=None):
        super().__init__(parent)
        self._thread = QThread()
        self._worker = _PredictionWorker(metadata)
        self._worker.moveToThread(self._thread)

        self._thread.started.connect(self._worker.run)
        self._worker.finished.connect(self._on_worker_finished)

    def start(self):
        self._thread.start()

    def _on_worker_finished(self, result):
        self.finished.emit(result)
        self._thread.quit()
        self._thread.wait()
