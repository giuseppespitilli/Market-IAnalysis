"""
alerts_page.py
----------------
Elenco delle notifiche buy/sell generate dal motore decisionale,
e configurazione dei canali di notifica (es. Telegram, email).
"""

from ui.pages.base_page import BasePage


class AlertsPage(BasePage):
    def __init__(self, parent=None):
        super().__init__(
            title="Notifiche",
            subtitle="Segnali di buy/sell generati e canali di notifica.",
            parent=parent,
        )
