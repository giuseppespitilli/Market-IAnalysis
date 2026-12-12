"""
prediction_chart_widget.py
------------------------------
Estende CandlestickChartWidget aggiungendo un layer di marker
sovrapposto al pannello prezzo che mostra le previsioni del modello
candela per candela, confrontate con il risultato reale.

Visualizzazione:
  - Triangolo UP verde pieno   = modello ha previsto Su  ed era corretto
  - Triangolo UP rosso vuoto   = modello ha previsto Su  ma era sbagliato
  - Triangolo DOWN verde pieno = modello ha previsto Giu ed era corretto
  - Triangolo DOWN rosso vuoto = modello ha previsto Giu ma era sbagliato
  - Cerchio grigio piccolo     = modello ha previsto Laterale (neutro)

Solo i dati del TEST SET vengono mostrati con i marker: mostrare anche
il training set farebbe sembrare il modello artificialmente bravo,
perché ricorda quei dati. Il grafico a candele mostra comunque tutto
il dataset per contestualizzare, ma i marker partono solo dal punto
di inizio del test set.
"""

from typing import List, Optional

import pyqtgraph as pg
from PySide6.QtGui import QColor

from ui.widgets.candlestick_chart_widget import CandlestickChartWidget
from core.market_data_client import Candle
from core.feature_engineering import LABEL_UP, LABEL_DOWN, LABEL_FLAT
from styles.theme import COLORS


class PredictionChartWidget(CandlestickChartWidget):
    """
    CandlestickChartWidget con un layer aggiuntivo di marker che
    mostrano le previsioni del modello, colorate in base alla
    correttezza (pieno = corretto, vuoto = sbagliato).
    """

    def __init__(self, parent=None):
        super().__init__(parent)

        self._pred_scatter_correct: Optional[pg.ScatterPlotItem] = None
        self._pred_scatter_wrong: Optional[pg.ScatterPlotItem] = None
        self._pred_scatter_flat: Optional[pg.ScatterPlotItem] = None

    def set_predictions(
        self,
        candles: List[Candle],
        predictions: List[int],
        true_labels: List[int],
        test_start_index: int,
    ) -> None:
        """
        Aggiorna il grafico con le candele e sovrappone i marker di
        previsione sul solo test set.

        candles: tutte le candele del dataset (il grafico mostra tutto
            per contestualizzare, i marker solo il test set)
        predictions: lista di int (LABEL_UP/DOWN/FLAT) di lunghezza
            pari al test set
        true_labels: etichette reali per confronto, stessa lunghezza
        test_start_index: indice nella lista candles da cui inizia il
            test set; i marker vengono posizionati solo da qui in poi
        """
        self.set_candles(candles)
        self._clear_prediction_markers()

        if not predictions or not true_labels:
            return

        n_test = len(predictions)
        test_candles = candles[test_start_index: test_start_index + n_test]

        if not test_candles:
            return

        correct_spots = []
        wrong_spots = []
        flat_spots = []

        for i, (pred, true, candle) in enumerate(zip(predictions, true_labels, test_candles)):
            x = test_start_index + i
            correct = (pred == true)

            if pred == LABEL_UP:
                y = candle.high * 1.003
                spot = {
                    'pos': (x, y), 'symbol': 't1', 'size': 10,
                    'pen': pg.mkPen(QColor(COLORS["success"]) if correct else QColor(COLORS["danger"]), width=1.5),
                    'brush': pg.mkBrush(QColor(COLORS["success"]) if correct else None),
                }
                (correct_spots if correct else wrong_spots).append(spot)

            elif pred == LABEL_DOWN:
                y = candle.low * 0.997
                spot = {
                    'pos': (x, y), 'symbol': 't', 'size': 10,
                    'pen': pg.mkPen(QColor(COLORS["success"]) if correct else QColor(COLORS["danger"]), width=1.5),
                    'brush': pg.mkBrush(QColor(COLORS["success"]) if correct else None),
                }
                (correct_spots if correct else wrong_spots).append(spot)

            else:  # LABEL_FLAT
                flat_spots.append({
                    'pos': (x, candle.close), 'symbol': 'o', 'size': 5,
                    'pen': pg.mkPen(None),
                    'brush': pg.mkBrush(QColor(COLORS["text_disabled"])),
                })

        price_plot = self._price_plot

        if correct_spots:
            self._pred_scatter_correct = pg.ScatterPlotItem(spots=correct_spots)
            price_plot.addItem(self._pred_scatter_correct)

        if wrong_spots:
            self._pred_scatter_wrong = pg.ScatterPlotItem(spots=wrong_spots)
            price_plot.addItem(self._pred_scatter_wrong)

        if flat_spots:
            self._pred_scatter_flat = pg.ScatterPlotItem(spots=flat_spots)
            price_plot.addItem(self._pred_scatter_flat)

    def _clear_prediction_markers(self) -> None:
        for attr in ('_pred_scatter_correct', '_pred_scatter_wrong', '_pred_scatter_flat'):
            item = getattr(self, attr, None)
            if item is not None:
                self._price_plot.removeItem(item)
                setattr(self, attr, None)
