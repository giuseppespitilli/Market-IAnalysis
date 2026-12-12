"""
model_store.py
------------------
Persistenza dei modelli allenati (core.model_training) su disco, con
un indice SQLite leggero per i metadati — stesso pattern già usato per
market_data_store.py e pattern_statistics_store.py.

Ogni modello viene salvato in un file separato (formato nativo pickle
per gli oggetti scikit-learn-compatibili come LGBMClassifier),
nominato in modo univoco da asset+timeframe+orizzonte+soglia+timestamp,
così modelli diversi per la stessa combinazione asset/timeframe (es.
allenati con parametri diversi, o in momenti diversi) convivono senza
sovrascriversi a vicenda.

Struttura su disco:
  ~/.cryptotrader/models/
      BTCUSDT_1h_h5_t0p5_20260630_153000.pkl   <- modello serializzato
      _index.db                                  <- metadati
"""

import logging
import pickle
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional, Any
import json

from core.config_manager import CONFIG_DIR

logger = logging.getLogger("cryptotrader.model_store")

MODELS_DIR = CONFIG_DIR / "models"
INDEX_DB_FILE = MODELS_DIR / "_index.db"


@dataclass
class ModelMetadata:
    """Metadati di un modello salvato, sufficienti per popolare una
    tabella riassuntiva in UI senza dover caricare il file del modello
    vero e proprio (potenzialmente pesante) solo per mostrarne lo stato."""
    model_id: str  # identificatore univoco, anche nome file senza estensione
    symbol: str
    timeframe: str
    horizon: int
    threshold_pct: float
    train_fraction: float
    model_type: str   # es. "LightGBM Classifier" — per supportare tipi diversi in futuro
    accuracy: float
    baseline_accuracy: float
    train_samples: int
    test_samples: int
    feature_columns: List[str]
    created_at: Optional[datetime]


def _get_connection() -> sqlite3.Connection:
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(INDEX_DB_FILE))
    connection.execute("""
        CREATE TABLE IF NOT EXISTS model_index (
            model_id TEXT PRIMARY KEY,
            symbol TEXT NOT NULL,
            timeframe TEXT NOT NULL,
            horizon INTEGER NOT NULL,
            threshold_pct REAL NOT NULL,
            train_fraction REAL NOT NULL,
            model_type TEXT NOT NULL DEFAULT 'LightGBM Classifier',
            accuracy REAL NOT NULL,
            baseline_accuracy REAL NOT NULL,
            train_samples INTEGER NOT NULL,
            test_samples INTEGER NOT NULL,
            feature_columns_json TEXT NOT NULL,
            created_at_utc TEXT NOT NULL
        )
    """)
    # Migrazione: aggiunge la colonna model_type se il database esistente
    # non la contiene ancora (utente che aggiorna da una versione precedente).
    try:
        connection.execute("ALTER TABLE model_index ADD COLUMN model_type TEXT NOT NULL DEFAULT 'LightGBM Classifier'")
        connection.commit()
    except sqlite3.OperationalError:
        pass  # colonna già presente, nessuna azione necessaria
    return connection


def _build_model_id(symbol: str, timeframe: str, horizon: int, threshold_pct: float) -> str:
    timestamp_str = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    threshold_str = str(threshold_pct).replace(".", "p")
    return f"{symbol}_{timeframe}_h{horizon}_t{threshold_str}_{timestamp_str}"


def _model_file_path(model_id: str) -> Path:
    return MODELS_DIR / f"{model_id}.pkl"


def save_model(
    model: Any,
    symbol: str,
    timeframe: str,
    horizon: int,
    threshold_pct: float,
    train_fraction: float,
    accuracy: float,
    baseline_accuracy: float,
    train_samples: int,
    test_samples: int,
    feature_columns: List[str],
    model_type: str = "LightGBM Classifier",
) -> str:
    """
    Salva il modello allenato su disco e registra i suoi metadati
    nell'indice. Restituisce il model_id assegnato.
    """
    MODELS_DIR.mkdir(parents=True, exist_ok=True)

    model_id = _build_model_id(symbol, timeframe, horizon, threshold_pct)
    file_path = _model_file_path(model_id)

    with open(file_path, "wb") as f:
        pickle.dump(model, f)

    connection = _get_connection()
    with connection:
        connection.execute("""
            INSERT INTO model_index
                (model_id, symbol, timeframe, horizon, threshold_pct, train_fraction,
                 model_type, accuracy, baseline_accuracy, train_samples, test_samples,
                 feature_columns_json, created_at_utc)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            model_id, symbol, timeframe, horizon, threshold_pct, train_fraction,
            model_type, accuracy, baseline_accuracy, train_samples, test_samples,
            json.dumps(feature_columns),
            datetime.now(timezone.utc).isoformat(),
        ))
    connection.close()

    return model_id


def load_model(model_id: str) -> Optional[Any]:
    """Carica il modello dal file su disco. Restituisce None se il
    file non esiste o non è leggibile, invece di sollevare un'eccezione
    che il chiamante dovrebbe gestire ad ogni richiamo."""
    file_path = _model_file_path(model_id)
    if not file_path.is_file():
        return None

    try:
        with open(file_path, "rb") as f:
            return pickle.load(f)
    except (pickle.PickleError, EOFError, AttributeError) as exc:
        logger.warning("Impossibile caricare il modello %s: %s", model_id, exc)
        return None


def list_models(symbol: Optional[str] = None) -> List[ModelMetadata]:
    """
    Elenca i modelli salvati (opzionalmente filtrati per asset),
    ordinati dal più recente al meno recente. Legge solo l'indice
    SQLite, non i file dei modelli (potenzialmente pesanti).
    """
    if not INDEX_DB_FILE.is_file():
        return []

    try:
        connection = _get_connection()
        if symbol is not None:
            cursor = connection.execute(
                "SELECT * FROM model_index WHERE symbol = ? ORDER BY created_at_utc DESC",
                (symbol,),
            )
        else:
            cursor = connection.execute(
                "SELECT * FROM model_index ORDER BY created_at_utc DESC"
            )
        columns = [description[0] for description in cursor.description]
        rows = cursor.fetchall()
        connection.close()
    except sqlite3.Error as exc:
        logger.warning("Impossibile leggere l'indice dei modelli: %s", exc)
        return []

    results = []
    for row in rows:
        record = dict(zip(columns, row))
        try:
            created_at = datetime.fromisoformat(record["created_at_utc"])
        except (ValueError, TypeError):
            created_at = None

        try:
            feature_columns = json.loads(record["feature_columns_json"])
        except (json.JSONDecodeError, TypeError):
            feature_columns = []

        results.append(ModelMetadata(
            model_id=record["model_id"],
            symbol=record["symbol"],
            timeframe=record["timeframe"],
            horizon=record["horizon"],
            threshold_pct=record["threshold_pct"],
            train_fraction=record["train_fraction"],
            model_type=record.get("model_type", "LightGBM Classifier"),
            accuracy=record["accuracy"],
            baseline_accuracy=record["baseline_accuracy"],
            train_samples=record["train_samples"],
            test_samples=record["test_samples"],
            feature_columns=feature_columns,
            created_at=created_at,
        ))

    return results


def delete_model(model_id: str) -> None:
    """Elimina il file del modello e la relativa riga nell'indice, se
    presenti."""
    file_path = _model_file_path(model_id)
    try:
        file_path.unlink(missing_ok=True)
    except OSError as exc:
        logger.warning("Impossibile eliminare il file del modello %s: %s", model_id, exc)

    try:
        connection = _get_connection()
        with connection:
            connection.execute("DELETE FROM model_index WHERE model_id = ?", (model_id,))
        connection.close()
    except sqlite3.Error as exc:
        logger.warning("Impossibile aggiornare l'indice dopo l'eliminazione: %s", exc)
