"""
candlestick_chart_widget.py
-------------------------------
Grafico a candele multi-pannello, costruito con pyqtgraph:

  - Pannello prezzo: candele giapponesi + SMA/EMA + Bande di Bollinger
    (tutti nella stessa scala di prezzo, quindi sovrapposti)
  - Pannello volume: barre colorate come la candela corrispondente
  - Pannello RSI: linea + soglie 30/70
  - Pannello MACD: linea MACD + linea segnale + istogramma

Tutti i pannelli condividono lo stesso asse X (collegato tramite
setXLink), così zoom e pan restano sincronizzati. Un crosshair
verticale, sincronizzato su tutti i pannelli, mostra i valori della
candela sotto il cursore in un piccolo riquadro informativo.

Una legenda di "chip" cliccabili sopra il grafico permette di
accendere/spegnere ogni indicatore; RSI e MACD, occupando pannelli
propri, vengono mostrati/nascosti insieme al pannello stesso.

pyqtgraph non fornisce un widget "candlestick" pronto: la soluzione
raccomandata dalla documentazione ufficiale è un GraphicsObject
personalizzato che disegna in un QPicture (per performance: molto
più rapido che disegnare ogni candela singolarmente ad ogni frame).
"""

from typing import List, Optional

import pyqtgraph as pg
from PySide6.QtCore import QRectF, QPointF, Qt, Signal
from PySide6.QtGui import QPicture, QPainter, QColor, QPen, QBrush, QFont
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame

from styles.theme import COLORS
from core.market_data_client import Candle
from core.technical_indicators import (
    simple_moving_average,
    exponential_moving_average,
    relative_strength_index,
    macd as compute_macd,
    bollinger_bands as compute_bollinger_bands,
)


# ---------------------------------------------------------------------------
# Item grafici personalizzati (candele, barre di volume)
# ---------------------------------------------------------------------------

class CandlestickItem(pg.GraphicsObject):
    """
    Disegna una serie di candele giapponesi in stile solido/pieno:
      - Rialzista (close >= open): corpo PIENO VERDE
      - Ribassista (close < open): corpo PIENO ROSSO
    Ombre e bordi usano linee cosmetiche sottili (1 pixel).
    La larghezza a 0.5 garantisce una distanza netta e costante tra le candele.
    """

    def __init__(self, candles: List[Candle]):
        super().__init__()
        self._candles = candles
        self._picture = QPicture()
        self._bounding_rect = QRectF()
        self._generate_picture()

    def _generate_picture(self):
        painter = QPainter(self._picture)

        if not self._candles:
            painter.end()
            return

        # Impostiamo la larghezza del corpo a 0.5 come richiesto.
        # Lascia esattamente il 50% di spazio vuoto tra una candela e l'altra.
        body_width = 0.5
        
        bullish_color = QColor(COLORS["success"])
        bearish_color = QColor(COLORS["danger"])

        min_low = min(c.low for c in self._candles)
        max_high = max(c.high for c in self._candles)
        price_range = max_high - min_low

        for index, candle in enumerate(self._candles):
            is_bullish = candle.close >= candle.open
            color = bullish_color if is_bullish else bearish_color

            # --- OMBRE (High-Low) ---
            # Linea cosmetica: resta spessa 1 pixel indipendentemente dallo zoom
            shadow_pen = QPen(color, 1)
            shadow_pen.setCosmetic(True)
            painter.setPen(shadow_pen)
            
            painter.drawLine(
                QPointF(index, candle.low),
                QPointF(index, candle.high),
            )

            body_top = max(candle.open, candle.close)
            body_bottom = min(candle.open, candle.close)

            # --- CORPO DELLA CANDELA (Sempre Pieno) ---
            body_pen = QPen(color, 1)
            body_pen.setCosmetic(True)
            painter.setPen(body_pen)
            painter.setBrush(QBrush(color))  # Colora interamente il corpo (verde o rosso)

            if body_top == body_bottom:
                # Candela "piatta" (open == close, spesso anche high == low
                # su asset a bassissima liquidità o un singolo trade
                # isolato): un rettangolo con altezza calcolata come
                # frazione del range di TUTTA la serie può risultare
                # enorme in valore assoluto se quel range è ampio (es.
                # un asset che nella stessa serie passa da poche unità
                # a migliaia), producendo un corpo che sembra "alto come
                # tutto il grafico". Per evitarlo, in questo caso
                # disegniamo una linea orizzontale con spessore
                # COSMETICO (fisso in pixel sullo schermo, non in unità
                # di prezzo): resta sempre sottile e visibile, mai
                # sproporzionata, indipendentemente dalla scala dei dati.
                flat_pen = QPen(color, 3)
                flat_pen.setCosmetic(True)
                painter.setPen(flat_pen)
                painter.drawLine(
                    QPointF(index - body_width / 2, body_top),
                    QPointF(index + body_width / 2, body_top),
                )
                continue

            # Disegna il corpo rettangolare
            painter.drawRect(QRectF(
                index - body_width / 2,
                body_bottom,
                body_width,
                body_top - body_bottom,
            ))

        painter.end()

        self._bounding_rect = QRectF(
            -1,
            min_low,
            len(self._candles) + 1,
            price_range,
        )

    def paint(self, painter, option, widget=None):
        painter.drawPicture(0, 0, self._picture)

    def boundingRect(self):
        return self._bounding_rect



class VolumeBarItem(pg.GraphicsObject):
    """
    Disegna le barre di volume, una per candela, colorate in modo
    coerente con la candela corrispondente (verde se quel periodo è
    stato rialzista, rosso altrimenti). Stesso approccio QPicture
    della CandlestickItem, per le stesse ragioni di performance.
    """

    def __init__(self, candles: List[Candle]):
        super().__init__()
        self._candles = candles
        self._picture = QPicture()
        self._bounding_rect = QRectF()
        self._generate_picture()

    def _generate_picture(self):
        painter = QPainter(self._picture)

        if not self._candles:
            painter.end()
            return

        bar_width = 0.6
        bullish_color = QColor(COLORS["success"])
        bullish_color.setAlpha(160)
        bearish_color = QColor(COLORS["danger"])
        bearish_color.setAlpha(160)

        max_volume = max(c.volume for c in self._candles)

        for index, candle in enumerate(self._candles):
            is_bullish = candle.close >= candle.open
            color = bullish_color if is_bullish else bearish_color

            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(color))
            painter.drawRect(QRectF(
                index - bar_width / 2,
                0,
                bar_width,
                candle.volume,
            ))

        painter.end()

        self._bounding_rect = QRectF(
            -1,
            0,
            len(self._candles) + 1,
            max_volume if max_volume > 0 else 1.0,
        )

    def paint(self, painter, option, widget=None):
        painter.drawPicture(0, 0, self._picture)

    def boundingRect(self):
        return self._bounding_rect


def _filter_none(x_values: List[int], y_values: List[Optional[float]]):
    """Rimuove i punti dove l'indicatore non è ancora calcolabile
    (valore None), per non passare a pyqtgraph una lista con buchi."""
    filtered_x = []
    filtered_y = []
    for x, y in zip(x_values, y_values):
        if y is not None:
            filtered_x.append(x)
            filtered_y.append(y)
    return filtered_x, filtered_y


# ---------------------------------------------------------------------------
# Legenda interattiva: un "chip" cliccabile per indicatore
# ---------------------------------------------------------------------------

class IndicatorLegend(QWidget):
    """
    Riga di pulsanti "chip", uno per indicatore disponibile, con un
    pallino colorato coerente con la linea/elemento corrispondente sul
    grafico. Cliccando un chip si accende/spegne quell'indicatore.

    Emette toggled(indicator_key: str, is_active: bool) ogni volta che
    lo stato di un chip cambia.
    """

    toggled = Signal(str, bool)

    # (chiave interna, etichetta mostrata, colore del pallino, attivo di default)
    INDICATORS = [
        ("sma", "SMA 20", COLORS["accent"], True),
        ("ema", "EMA 50", COLORS["warning"], True),
        ("bollinger", "Bollinger", COLORS["text_secondary"], False),
        ("volume", "Volume", COLORS["success"], True),
        ("rsi", "RSI 14", COLORS["accent"], False),
        ("macd", "MACD", COLORS["warning"], False),
    ]

    def __init__(self, parent=None):
        super().__init__(parent)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        self._buttons = {}
        self._active_state = {}

        for key, label, color, default_active in self.INDICATORS:
            button = self._build_chip(key, label, color, default_active)
            self._buttons[key] = button
            self._active_state[key] = default_active
            layout.addWidget(button)

        layout.addStretch(1)

    def _build_chip(self, key: str, label: str, color: str, is_active: bool) -> QPushButton:
        button = QPushButton(f"●  {label}")
        button.setCheckable(True)
        button.setChecked(is_active)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setStyleSheet(self._chip_stylesheet(color))
        button.clicked.connect(lambda checked, k=key: self._on_chip_clicked(k, checked))
        return button

    def _chip_stylesheet(self, dot_color: str) -> str:
        return f"""
            QPushButton {{
                background-color: {COLORS['bg_elevated']};
                color: {COLORS['text_secondary']};
                border: 1px solid {COLORS['border']};
                border-radius: 12px;
                padding: 4px 12px;
                font-size: 11px;
            }}
            QPushButton:checked {{
                background-color: {COLORS['bg_active']};
                color: {COLORS['text_primary']};
                border: 1px solid {dot_color};
            }}
            QPushButton:hover {{
                background-color: {COLORS['bg_hover']};
            }}
        """

    def _on_chip_clicked(self, key: str, checked: bool):
        self._active_state[key] = checked
        self.toggled.emit(key, checked)

    def is_active(self, key: str) -> bool:
        return self._active_state.get(key, False)


# ---------------------------------------------------------------------------
# Widget principale: grafico multi-pannello
# ---------------------------------------------------------------------------

class CandlestickChartWidget(QWidget):
    """
    Widget completo: legenda + 4 pannelli sincronizzati (prezzo, volume,
    RSI, MACD) + crosshair con tooltip sincronizzato su tutti i pannelli.

    Uso tipico:
        chart = CandlestickChartWidget()
        chart.set_candles(lista_di_candele)

    Le medie mobili, Bollinger, volume, RSI e MACD vengono ricalcolati
    automaticamente su ogni nuova chiamata a set_candles(), in base allo
    stato corrente della legenda (quali indicatori sono attivi).
    """

    def __init__(self, parent=None):
        super().__init__(parent)

        pg.setConfigOption("background", COLORS["bg_primary"])
        pg.setConfigOption("foreground", COLORS["text_secondary"])

        self._candles: List[Candle] = []

        # Riferimenti agli item correnti, per poterli rimuovere prima
        # di ridisegnare. None quando l'indicatore non è attivo/disegnato.
        self._candlestick_item: Optional[CandlestickItem] = None
        self._volume_item: Optional[VolumeBarItem] = None
        self._sma_curve = None
        self._ema_curve = None
        self._bollinger_upper_curve = None
        self._bollinger_lower_curve = None
        self._rsi_curve = None
        self._macd_line_curve = None
        self._macd_signal_curve = None
        self._macd_histogram_items = []

        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(0, 0, 0, 0)
        outer_layout.setSpacing(6)

        self._legend = IndicatorLegend()
        self._legend.toggled.connect(self._on_indicator_toggled)
        outer_layout.addWidget(self._legend)

        # --- Pannello prezzo (candele + SMA/EMA/Bollinger) ---
        self._price_plot = pg.PlotWidget()
        self._configure_plot(self._price_plot, "Prezzo")
        self._price_plot.setMinimumHeight(220)
        outer_layout.addWidget(self._price_plot, stretch=4)

        # --- Pannello volume ---
        self._volume_plot = pg.PlotWidget()
        self._configure_plot(self._volume_plot, "Volume")
        self._volume_plot.setMaximumHeight(80)
        self._volume_plot.setXLink(self._price_plot)
        outer_layout.addWidget(self._volume_plot, stretch=1)

        # --- Pannello RSI ---
        self._rsi_plot = pg.PlotWidget()
        self._configure_plot(self._rsi_plot, "RSI")
        self._rsi_plot.setMaximumHeight(90)
        self._rsi_plot.setXLink(self._price_plot)
        self._rsi_plot.setYRange(0, 100)
        self._add_rsi_threshold_lines()
        outer_layout.addWidget(self._rsi_plot, stretch=1)
        self._rsi_plot.setVisible(False)

        # --- Pannello MACD ---
        self._macd_plot = pg.PlotWidget()
        self._configure_plot(self._macd_plot, "MACD")
        self._macd_plot.setMaximumHeight(90)
        self._macd_plot.setXLink(self._price_plot)
        outer_layout.addWidget(self._macd_plot, stretch=1)
        self._macd_plot.setVisible(False)

        self._all_plots = [self._price_plot, self._volume_plot, self._rsi_plot, self._macd_plot]

        self._setup_crosshair()

        # Riquadro informativo del crosshair (valori OHLCV della
        # candela sotto il cursore), posizionato sopra il pannello prezzo.
        self._info_label = QLabel("")
        self._info_label.setStyleSheet(f"""
            color: {COLORS['text_primary']};
            background-color: {COLORS['bg_elevated']};
            border: 1px solid {COLORS['border']};
            border-radius: 6px;
            padding: 4px 10px;
            font-size: 11px;
        """)
        self._info_label.setParent(self._price_plot)
        self._info_label.move(8, 4)
        self._info_label.hide()

    # ------------------------------------------------------------------
    def _configure_plot(self, plot_widget: pg.PlotWidget, left_label: str):
        plot_widget.showGrid(x=True, y=True, alpha=0.15)
        plot_widget.setMouseEnabled(x=True, y=True)
        plot_widget.getAxis("left").setLabel(left_label)
        plot_widget.getAxis("left").setWidth(55)

    def _add_rsi_threshold_lines(self):
        """Linee orizzontali tratteggiate alle soglie convenzionali 30/70,
        per leggere a colpo d'occhio le zone di ipercomprato/ipervenduto."""
        for threshold in (30, 70):
            line = pg.InfiniteLine(
                pos=threshold,
                angle=0,
                pen=pg.mkPen(COLORS["text_disabled"], width=1, style=Qt.PenStyle.DashLine),
            )
            self._rsi_plot.addItem(line)

    # ------------------------------------------------------------------
    # Crosshair sincronizzato su tutti i pannelli
    # ------------------------------------------------------------------
    def _setup_crosshair(self):
        self._crosshair_lines = []
        for plot_widget in self._all_plots:
            line = pg.InfiniteLine(
                angle=90,
                pen=pg.mkPen(COLORS["text_secondary"], width=1, style=Qt.PenStyle.DashLine),
            )
            line.setVisible(False)
            plot_widget.addItem(line, ignoreBounds=True)
            self._crosshair_lines.append(line)

        # Un solo proxy per pannello: ogni pannello ha le sue coordinate
        # locali, ma tutte condividono lo stesso asse X (setXLink), quindi
        # la posizione in "unità di indice candela" è la stessa per tutti.
        for plot_widget in self._all_plots:
            plot_widget.scene().sigMouseMoved.connect(self._on_mouse_moved)

        # Quando il mouse esce dall'area del grafico, nascondiamo il
        # crosshair e il riquadro informativo invece di lasciarli
        # "congelati" sull'ultima posizione.
        self.setMouseTracking(True)

    def _on_mouse_moved(self, scene_pos):
        if not self._candles:
            return

        # Usiamo sempre il pannello prezzo come riferimento per convertire
        # la posizione del mouse in coordinate del grafico (tutti i
        # pannelli condividono lo stesso asse X tramite setXLink, quindi
        # la coordinata x è equivalente in qualunque pannello la si legga).
        view_box = self._price_plot.getPlotItem().getViewBox()
        mouse_point = view_box.mapSceneToView(scene_pos)
        x_index = round(mouse_point.x())

        if x_index < 0 or x_index >= len(self._candles):
            self._info_label.hide()
            for line in self._crosshair_lines:
                line.setVisible(False)
            return

        for line in self._crosshair_lines:
            line.setPos(x_index)
            line.setVisible(True)

        candle = self._candles[x_index]
        self._info_label.setText(
            f"O: {self._format_price(candle.open)}  "
            f"H: {self._format_price(candle.high)}  "
            f"L: {self._format_price(candle.low)}  "
            f"C: {self._format_price(candle.close)}  "
            f"Vol: {self._format_volume(candle.volume)}"
        )
        self._info_label.show()
        self._info_label.adjustSize()

    @staticmethod
    def _format_price(value: float) -> str:
        return f"{value:,.6f}".rstrip("0").rstrip(".")

    @staticmethod
    def _format_volume(value: float) -> str:
        if value >= 1_000_000:
            return f"{value / 1_000_000:.2f}M"
        if value >= 1_000:
            return f"{value / 1_000:.2f}K"
        return f"{value:.2f}"

    # ------------------------------------------------------------------
    # Caricamento candele e ridisegno completo
    # ------------------------------------------------------------------
    def set_candles(self, candles: List[Candle]):
        """
        Sostituisce le candele mostrate e ridisegna tutti i pannelli,
        ricalcolando ogni indicatore attualmente attivo nella legenda.

        Forza sempre un nuovo autoRange su prezzo e volume, anche se
        l'utente ha precedentemente zoomato: senza questo, passare da
        una coppia con prezzi alti a una con prezzi molto più bassi
        lascia l'asse Y bloccato sul vecchio range (grafico schiacciato).
        """
        self._candles = candles

        self._clear_price_panel_items()
        self._clear_volume_panel()
        self._clear_rsi_panel()
        self._clear_macd_panel()
        self._info_label.hide()

        if not candles:
            return

        close_prices = [c.close for c in candles]

        self._candlestick_item = CandlestickItem(candles)
        self._price_plot.addItem(self._candlestick_item)

        if self._legend.is_active("sma"):
            self._draw_sma(close_prices)
        if self._legend.is_active("ema"):
            self._draw_ema(close_prices)
        if self._legend.is_active("bollinger"):
            self._draw_bollinger(close_prices)
        if self._legend.is_active("volume"):
            self._draw_volume(candles)
        if self._legend.is_active("rsi"):
            self._draw_rsi(close_prices)
        if self._legend.is_active("macd"):
            self._draw_macd(close_prices)

        self._price_plot.enableAutoRange(axis="xy")
        self._price_plot.autoRange()
        self._volume_plot.enableAutoRange(axis="xy")
        self._volume_plot.autoRange()

    # ------------------------------------------------------------------
    # Toggle indicatori dalla legenda
    # ------------------------------------------------------------------
    def _on_indicator_toggled(self, key: str, is_active: bool):
        if not self._candles:
            return

        close_prices = [c.close for c in self._candles]

        if key == "sma":
            self._clear_curve("_sma_curve")
            if is_active:
                self._draw_sma(close_prices)

        elif key == "ema":
            self._clear_curve("_ema_curve")
            if is_active:
                self._draw_ema(close_prices)

        elif key == "bollinger":
            self._clear_curve("_bollinger_upper_curve")
            self._clear_curve("_bollinger_lower_curve")
            if is_active:
                self._draw_bollinger(close_prices)

        elif key == "volume":
            self._clear_volume_panel()
            self._volume_plot.setVisible(is_active)
            if is_active:
                self._draw_volume(self._candles)

        elif key == "rsi":
            self._clear_rsi_panel()
            self._rsi_plot.setVisible(is_active)
            if is_active:
                self._draw_rsi(close_prices)

        elif key == "macd":
            self._clear_macd_panel()
            self._macd_plot.setVisible(is_active)
            if is_active:
                self._draw_macd(close_prices)

        self._price_plot.enableAutoRange(axis="xy")
        self._price_plot.autoRange()

    # ------------------------------------------------------------------
    # Disegno singoli indicatori
    # ------------------------------------------------------------------
    def _draw_sma(self, close_prices: List[float]):
        x_values = list(range(len(close_prices)))
        sma_values = simple_moving_average(close_prices, 20)
        x_plot, y_plot = _filter_none(x_values, sma_values)
        self._sma_curve = self._price_plot.plot(
            x_plot, y_plot, pen=pg.mkPen(COLORS["accent"], width=2),
        )

    def _draw_ema(self, close_prices: List[float]):
        x_values = list(range(len(close_prices)))
        ema_values = exponential_moving_average(close_prices, 50)
        x_plot, y_plot = _filter_none(x_values, ema_values)
        self._ema_curve = self._price_plot.plot(
            x_plot, y_plot, pen=pg.mkPen(COLORS["warning"], width=2),
        )

    def _draw_bollinger(self, close_prices: List[float]):
        x_values = list(range(len(close_prices)))
        bands = compute_bollinger_bands(close_prices, window=20, num_std_dev=2.0)

        x_upper, y_upper = _filter_none(x_values, bands.upper_band)
        x_lower, y_lower = _filter_none(x_values, bands.lower_band)

        band_pen = pg.mkPen(COLORS["text_secondary"], width=1, style=Qt.PenStyle.DashLine)
        self._bollinger_upper_curve = self._price_plot.plot(x_upper, y_upper, pen=band_pen)
        self._bollinger_lower_curve = self._price_plot.plot(x_lower, y_lower, pen=band_pen)

    def _draw_volume(self, candles: List[Candle]):
        self._volume_item = VolumeBarItem(candles)
        self._volume_plot.addItem(self._volume_item)
        self._volume_plot.enableAutoRange(axis="xy")
        self._volume_plot.autoRange()

    def _draw_rsi(self, close_prices: List[float]):
        x_values = list(range(len(close_prices)))
        rsi_values = relative_strength_index(close_prices, window=14)
        x_plot, y_plot = _filter_none(x_values, rsi_values)
        self._rsi_curve = self._rsi_plot.plot(
            x_plot, y_plot, pen=pg.mkPen(COLORS["accent"], width=2),
        )

    def _draw_macd(self, close_prices: List[float]):
        x_values = list(range(len(close_prices)))
        result = compute_macd(close_prices, fast_window=12, slow_window=26, signal_window=9)

        x_macd, y_macd = _filter_none(x_values, result.macd_line)
        x_signal, y_signal = _filter_none(x_values, result.signal_line)

        self._macd_line_curve = self._macd_plot.plot(
            x_macd, y_macd, pen=pg.mkPen(COLORS["accent"], width=2),
        )
        self._macd_signal_curve = self._macd_plot.plot(
            x_signal, y_signal, pen=pg.mkPen(COLORS["warning"], width=2),
        )

        self._macd_histogram_items = self._build_macd_histogram(x_values, result.histogram)
        for item in self._macd_histogram_items:
            self._macd_plot.addItem(item)

        self._macd_plot.enableAutoRange(axis="xy")
        self._macd_plot.autoRange()

    def _build_macd_histogram(self, x_values: List[int], histogram: List[Optional[float]]):
        """
        Costruisce l'istogramma MACD come due BarGraphItem separati (uno
        per le barre positive, uno per le negative), ciascuno con un
        singolo colore: verde per momentum crescente, rosso per calante.

        Usare due item a colore singolo, invece di un solo BarGraphItem
        con una lista di colori per barra, evita di dipendere da un
        parametro (liste di brush per singola barra) che varia tra
        versioni di pyqtgraph: un singolo colore per item è supportato
        in modo identico in ogni versione.
        """
        x_plot, y_plot = _filter_none(x_values, histogram)
        if not x_plot:
            return []

        positive_x = [x for x, y in zip(x_plot, y_plot) if y >= 0]
        positive_y = [y for y in y_plot if y >= 0]
        negative_x = [x for x, y in zip(x_plot, y_plot) if y < 0]
        negative_y = [y for y in y_plot if y < 0]

        items = []
        if positive_x:
            items.append(pg.BarGraphItem(
                x=positive_x, height=positive_y, width=0.6,
                brush=pg.mkBrush(COLORS["success"]), pen=None,
            ))
        if negative_x:
            items.append(pg.BarGraphItem(
                x=negative_x, height=negative_y, width=0.6,
                brush=pg.mkBrush(COLORS["danger"]), pen=None,
            ))
        return items

    # ------------------------------------------------------------------
    # Pulizia pannelli
    # ------------------------------------------------------------------
    def _clear_price_panel_items(self):
        if self._candlestick_item is not None:
            self._price_plot.removeItem(self._candlestick_item)
            self._candlestick_item = None
        self._clear_curve("_sma_curve")
        self._clear_curve("_ema_curve")
        self._clear_curve("_bollinger_upper_curve")
        self._clear_curve("_bollinger_lower_curve")

    def _clear_curve(self, attribute_name: str):
        """
        Rimuove la curva memorizzata nell'attributo indicato, dal
        pannello a cui appartiene. L'associazione attributo -> pannello
        è esplicita (vedi _curve_owner_plot), per evitare di dover
        "indovinare" da quale PlotWidget rimuovere l'item.
        """
        curve = getattr(self, attribute_name)
        if curve is None:
            return

        owner_plot = self._curve_owner_plot(attribute_name)
        owner_plot.removeItem(curve)
        setattr(self, attribute_name, None)

    def _curve_owner_plot(self, attribute_name: str) -> pg.PlotWidget:
        price_panel_curves = {
            "_sma_curve", "_ema_curve",
            "_bollinger_upper_curve", "_bollinger_lower_curve",
        }
        if attribute_name in price_panel_curves:
            return self._price_plot
        if attribute_name == "_rsi_curve":
            return self._rsi_plot
        if attribute_name in {"_macd_line_curve", "_macd_signal_curve"}:
            return self._macd_plot
        raise ValueError(f"Pannello non noto per l'attributo curva: {attribute_name}")

    def _clear_volume_panel(self):
        if self._volume_item is not None:
            self._volume_plot.removeItem(self._volume_item)
            self._volume_item = None

    def _clear_rsi_panel(self):
        self._clear_curve("_rsi_curve")

    def _clear_macd_panel(self):
        self._clear_curve("_macd_line_curve")
        self._clear_curve("_macd_signal_curve")
        for item in self._macd_histogram_items:
            self._macd_plot.removeItem(item)
        self._macd_histogram_items = []
