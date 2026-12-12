"""
main.py
--------
Entry point dell'applicazione CryptoTrader.

Esecuzione:
    python main.py

Requisiti:
    pip install PySide6
"""

import sys
import logging

from PySide6.QtWidgets import QApplication

from ui.main_window import MainWindow


def _configure_logging():
    """Logging di base su console, utile in questa fase di debug per
    vedere il dettaglio degli errori di connessione a Binance (codice
    di errore, messaggio originale) senza dover cercarlo solo nella UI."""
    logging.basicConfig(
        level=logging.DEBUG,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )


def main():
    _configure_logging()

    app = QApplication(sys.argv)
    app.setApplicationName("CryptoTrader")

    window = MainWindow()
    window.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
