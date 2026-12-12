"""
model_training_worker.py
----------------------------
Esegue l'intera pipeline di training (feature engineering, label,
split temporale, training LightGBM, salvataggio) in un thread separato
da quello dell'interfaccia grafica: l'allenamento di un modello,
anche se relativamente veloce per LightGBM, può comunque richiedere
da qualche secondo a decine di secondi a seconda della quantità di
dati e del numero di alberi richiesti — bloccherebbe la finestra se
eseguito nel thread della UI.
"""

import logging
from dataclasses import dataclass
from typing import List, Optional

from PySide6.QtCore import QObject, QThread, Signal

from core.market_data_store import load_candles_df
from core.feature_engineering import (
    build_features,
    build_classification_label,
    drop_rows_with_missing_features,
)
from core.model_training import (
    split_train_test_temporal,
    train_classifier,
    compute_baseline_accuracy,
    TrainingResult,
)
from core.model_store import save_model

logger = logging.getLogger("cryptotrader.model_training_worker")


@dataclass
class TrainingRequest:
    """Parametri completi per una richiesta di training, raccolti in
    un'unica struttura per semplificare il passaggio tra UI e worker."""
    symbol: str
    timeframe: str
    horizon: int
    threshold_pct: float
    train_fraction: float
    feature_columns: List[str]
    num_leaves: int
    max_depth: int
    learning_rate: float
    n_estimators: int
    min_child_samples: int
    model_type: str = "LightGBM Classifier"


@dataclass
class TrainingOutcome:
    """Esito completo restituito dal worker alla UI: include sia il
    risultato del training (metriche, importanza feature) sia
    l'identificatore del modello salvato su disco."""
    success: bool
    message: str
    model_id: Optional[str] = None
    training_result: Optional[TrainingResult] = None
    baseline_accuracy: Optional[float] = None


class _TrainingWorker(QObject):

    finished = Signal(object)  # TrainingOutcome

    def __init__(self, request: TrainingRequest):
        super().__init__()
        self._request = request

    def run(self):
        request = self._request

        try:
            df = load_candles_df(request.symbol, request.timeframe)
            if df is None or df.empty:
                self.finished.emit(TrainingOutcome(
                    success=False,
                    message=f"Nessun dato disponibile per {request.symbol} {request.timeframe}. "
                            f"Scaricalo prima dalla pagina 'Dati Storici'.",
                ))
                return

            df_features = build_features(df)
            df_labeled = build_classification_label(
                df_features, horizon=request.horizon, threshold_pct=request.threshold_pct,
            )

            required_columns = request.feature_columns + ["label"]
            df_clean = drop_rows_with_missing_features(df_labeled, required_columns)

            if len(df_clean) < 50:
                self.finished.emit(TrainingOutcome(
                    success=False,
                    message=f"Dati insufficienti dopo la pulizia ({len(df_clean)} righe valide, "
                            f"ne servono almeno 50). Scarica più storico o riduci l'orizzonte.",
                ))
                return

            split = split_train_test_temporal(
                df_clean, feature_columns=request.feature_columns,
                label_column="label", train_fraction=request.train_fraction,
            )

            baseline_accuracy = compute_baseline_accuracy(split.y_test)

            training_result = train_classifier(
                split,
                num_leaves=request.num_leaves,
                max_depth=request.max_depth,
                learning_rate=request.learning_rate,
                n_estimators=request.n_estimators,
                min_child_samples=request.min_child_samples,
            )

            model_id = save_model(
                training_result.model,
                symbol=request.symbol,
                timeframe=request.timeframe,
                horizon=request.horizon,
                threshold_pct=request.threshold_pct,
                train_fraction=request.train_fraction,
                accuracy=training_result.accuracy,
                baseline_accuracy=baseline_accuracy,
                train_samples=training_result.train_samples,
                test_samples=training_result.test_samples,
                feature_columns=training_result.feature_columns,
                model_type=request.model_type,
            )

            self.finished.emit(TrainingOutcome(
                success=True,
                message="Training completato e modello salvato.",
                model_id=model_id,
                training_result=training_result,
                baseline_accuracy=baseline_accuracy,
            ))

        except ImportError as exc:
            self.finished.emit(TrainingOutcome(success=False, message=str(exc)))
        except ValueError as exc:
            self.finished.emit(TrainingOutcome(success=False, message=str(exc)))
        except Exception as exc:
            logger.exception("Errore imprevisto durante il training")
            self.finished.emit(TrainingOutcome(
                success=False,
                message=f"Errore imprevisto durante il training: {type(exc).__name__} — {exc}",
            ))


class ModelTrainingController(QObject):
    """
    Interfaccia pubblica usata dalla pagina Modelli per avviare un
    training in background.

    Uso tipico:
        controller = ModelTrainingController(request)
        controller.finished.connect(self._on_training_finished)
        controller.start()
    """

    finished = Signal(object)  # TrainingOutcome

    def __init__(self, request: TrainingRequest, parent=None):
        super().__init__(parent)
        self._thread = QThread()
        self._worker = _TrainingWorker(request)
        self._worker.moveToThread(self._thread)

        self._thread.started.connect(self._worker.run)
        self._worker.finished.connect(self._on_worker_finished)

    def start(self):
        self._thread.start()

    def _on_worker_finished(self, outcome):
        self.finished.emit(outcome)
        self._thread.quit()
        self._thread.wait()
