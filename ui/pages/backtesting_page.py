"""
backtesting_page.py
---------------------
Esecuzione e analisi dei backtest delle strategie su dati storici,
con metriche di performance (rendimento, drawdown, win rate, ecc.).
"""

from ui.pages.base_page import BasePage


class BacktestingPage(BasePage):
    def __init__(self, parent=None):
        super().__init__(
            title="Backtesting",
            subtitle="Testa le strategie su dati storici prima di usarle dal vivo.",
            parent=parent,
        )
