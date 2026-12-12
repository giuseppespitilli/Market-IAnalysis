"""
model_training.py
---------------------
Allenamento di un modello di classificazione (LightGBM) per prevedere
la direzione futura del prezzo, a partire dalle feature costruite in
feature_engineering.py.

PRINCIPIO FONDAMENTALE SULLA VALIDAZIONE: per serie temporali, lo
split train/test NON può essere casuale. Mescolare righe a caso
introdurrebbe data leakage — il modello "vedrebbe" indirettamente
informazioni dal futuro durante il training (es. feature calcolate
con finestre mobili che si sovrappongono tra una riga di training e
una di test vicine nel tempo), illudendo su una performance che non
si replicherebbe mai su dati realmente mai visti.

Usiamo quindi uno SPLIT TEMPORALE: le righe più vecchie (80%, default)
vanno nel training set, le righe più recenti (20%) nel test set. Così
la valutazione simula esattamente la situazione reale in cui il
modello dovrà fare previsioni su dati futuri mai visti durante il suo
allenamento — l'unico tipo di validazione onesta per questo problema.
"""

import logging
from dataclasses import dataclass
from typing import List, Dict

import pandas as pd

logger = logging.getLogger("cryptotrader.model_training")


@dataclass
class TrainTestSplit:
    """Risultato dello split temporale: train e test set separati,
    con gli indici originali preservati per poter sempre risalire a
    quali righe del dataset di partenza appartengono a quale parte."""
    X_train: pd.DataFrame
    y_train: pd.Series
    X_test: pd.DataFrame
    y_test: pd.Series
    train_start_index: int
    train_end_index: int
    test_start_index: int
    test_end_index: int


def split_train_test_temporal(
    df: pd.DataFrame,
    feature_columns: List[str],
    label_column: str = "label",
    train_fraction: float = 0.8,
) -> TrainTestSplit:
    """
    Divide il DataFrame (già pulito da NaN, vedi
    feature_engineering.drop_rows_with_missing_features) in training
    set e test set secondo l'ordine temporale: le prime
    `train_fraction` righe (le più vecchie, assumendo che il DataFrame
    sia ordinato cronologicamente come lo sono sempre i nostri dati di
    mercato) vanno in training, il resto (le più recenti) in test.

    Solleva ValueError se il DataFrame non contiene abbastanza righe
    per produrre almeno qualche esempio in entrambi gli insiemi,
    invece di restituire un test set vuoto che darebbe metriche
    fuorvianti (es. un'accuracy "perfetta" calcolata su zero esempi).
    """
    if len(df) < 20:
        raise ValueError(
            f"Dataset troppo piccolo per uno split train/test affidabile "
            f"({len(df)} righe disponibili, ne servono almeno 20)."
        )

    split_index = int(len(df) * train_fraction)

    if split_index == 0 or split_index >= len(df):
        raise ValueError(
            f"train_fraction={train_fraction} non produce uno split valido "
            f"per un dataset di {len(df)} righe."
        )

    train_df = df.iloc[:split_index]
    test_df = df.iloc[split_index:]

    return TrainTestSplit(
        X_train=train_df[feature_columns].reset_index(drop=True),
        y_train=train_df[label_column].reset_index(drop=True),
        X_test=test_df[feature_columns].reset_index(drop=True),
        y_test=test_df[label_column].reset_index(drop=True),
        train_start_index=0,
        train_end_index=split_index - 1,
        test_start_index=split_index,
        test_end_index=len(df) - 1,
    )


@dataclass
class TrainingResult:
    """Esito completo di un training: il modello stesso più tutte le
    metriche di validazione necessarie per giudicare onestamente se
    vale la pena fidarsene."""
    model: object  # lightgbm.LGBMClassifier addestrato
    feature_columns: List[str]
    accuracy: float
    confusion_matrix: List[List[int]]  # righe=verità, colonne=predizione
    class_labels: List[int]
    class_report: Dict  # precision/recall/f1 per classe (da classification_report)
    feature_importance: Dict[str, float]  # nome feature -> importanza relativa
    train_samples: int
    test_samples: int
    train_class_distribution: Dict[int, int]
    test_class_distribution: Dict[int, int]


def train_classifier(
    split: TrainTestSplit,
    num_leaves: int = 31,
    max_depth: int = -1,
    learning_rate: float = 0.05,
    n_estimators: int = 200,
    min_child_samples: int = 20,
    random_state: int = 42,
) -> TrainingResult:
    """
    Allena un classificatore LightGBM sui dati di training e lo valida
    sul test set (mai visto durante il training, grazie allo split
    temporale già applicato a monte).

    I parametri di default sono valori ragionevoli e prudenti per
    dataset di dimensioni moderate (decine di migliaia di righe):
    num_leaves e max_depth contenuti, learning_rate basso compensato
    da un numero di alberi (n_estimators) non eccessivo, min_child_samples
    relativamente alto — tutte scelte che favoriscono un modello meno
    soggetto a overfitting rispetto a una configurazione "aggressiva",
    a costo di una capacità di apprendimento più contenuta. Vanno
    considerati un punto di partenza, non valori ottimali in assoluto:
    sperimentare con altri valori e confrontare i risultati è parte
    naturale del processo.

    Solleva ImportError con un messaggio chiaro se lightgbm non è
    installato, invece di un traceback criptico.
    """
    try:
        import lightgbm as lgb
    except ImportError as exc:
        raise ImportError(
            "La libreria lightgbm non è installata. Installala con: "
            "pip install lightgbm"
        ) from exc

    from sklearn.metrics import accuracy_score, confusion_matrix, classification_report

    model = lgb.LGBMClassifier(
        num_leaves=num_leaves,
        max_depth=max_depth,
        learning_rate=learning_rate,
        n_estimators=n_estimators,
        min_child_samples=min_child_samples,
        random_state=random_state,
        verbosity=-1,
    )

    model.fit(split.X_train, split.y_train)

    predictions = model.predict(split.X_test)

    accuracy = float(accuracy_score(split.y_test, predictions))

    class_labels = sorted(split.y_train.unique().tolist())
    cm = confusion_matrix(split.y_test, predictions, labels=class_labels)

    report = classification_report(
        split.y_test, predictions, labels=class_labels, output_dict=True, zero_division=0,
    )

    feature_importance_values = model.feature_importances_
    total_importance = feature_importance_values.sum()
    if total_importance > 0:
        normalized_importance = feature_importance_values / total_importance
    else:
        normalized_importance = feature_importance_values

    feature_importance = dict(zip(split.X_train.columns.tolist(), normalized_importance.tolist()))
    feature_importance = dict(
        sorted(feature_importance.items(), key=lambda item: item[1], reverse=True)
    )

    train_class_distribution = split.y_train.value_counts().to_dict()
    test_class_distribution = split.y_test.value_counts().to_dict()

    return TrainingResult(
        model=model,
        feature_columns=split.X_train.columns.tolist(),
        accuracy=accuracy,
        confusion_matrix=cm.tolist(),
        class_labels=class_labels,
        class_report=report,
        feature_importance=feature_importance,
        train_samples=len(split.X_train),
        test_samples=len(split.X_test),
        train_class_distribution={int(k): int(v) for k, v in train_class_distribution.items()},
        test_class_distribution={int(k): int(v) for k, v in test_class_distribution.items()},
    )


def compute_baseline_accuracy(y: pd.Series) -> float:
    """
    Calcola l'accuracy del classificatore "banale" che predice sempre
    la classe più frequente (baseline minima da battere). Un modello
    che non supera questo valore non sta imparando nulla di utile,
    indipendentemente da quanto la sua accuracy assoluta sembri alta:
    è un punto di paragone necessario, specialmente con classi
    sbilanciate (es. se il 70% delle candele sono "Laterale", un
    modello che predice sempre "Laterale" avrebbe il 70% di accuracy
    senza aver imparato nulla).
    """
    if len(y) == 0:
        return 0.0
    most_frequent_count = y.value_counts().iloc[0]
    return float(most_frequent_count / len(y))
