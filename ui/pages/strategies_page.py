"""
strategies_page.py
--------------------
Configurazione delle strategie di trading: regole di ingresso/uscita,
parametri di rischio, percentuali modificabili per breve/lungo termine.
"""

from ui.pages.base_page import BasePage


class StrategiesPage(BasePage):
    def __init__(self, parent=None):
        super().__init__(
            title="Strategie",
            subtitle="Configura le regole decisionali e i parametri di rischio.",
            parent=parent,
        )
