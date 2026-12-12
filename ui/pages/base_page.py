"""
base_page.py
------------
Classe base per tutte le pagine mostrate nel frame centrale.

Il contenuto della pagina (titolo, sottotitolo, e tutto ciò che le
sottoclassi aggiungono con add_content_widget) vive dentro una
QScrollArea verticale. Questo evita che pagine con molte sezioni
(es. Mercati, con tabelle + grafico + watchlist + news) vengano
"schiacciate" per forza dentro l'altezza disponibile della finestra:
se il contenuto è più alto della finestra, semplicemente scorre con
una scrollbar, invece di comprimere ogni sezione fino a renderla
illeggibile.

L'interfaccia pubblica per le sottoclassi resta identica a prima
(self.add_content_widget(widget)): il cambiamento è interno, non
richiede modifiche alle pagine che già usano BasePage.
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget, QVBoxLayout, QLabel, QScrollArea, QFrame

from styles.theme import COLORS, FONT_SIZE_TITLE


class BasePage(QWidget):

    def __init__(self, title: str, subtitle: str = "", parent=None):
        super().__init__(parent)

        # Layout esterno: occupa tutta la pagina ed ospita solo la
        # QScrollArea (nessun margine qui, i margini "visivi" della
        # pagina sono applicati al contenuto interno scrollabile).
        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(0, 0, 0, 0)
        outer_layout.setSpacing(0)

        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        scroll_area.setStyleSheet(f"""
            QScrollArea {{
                background-color: {COLORS['bg_primary']};
                border: none;
            }}
        """)

        content_widget = QWidget()
        content_widget.setStyleSheet(f"background-color: {COLORS['bg_primary']};")

        self._layout = QVBoxLayout(content_widget)
        self._layout.setContentsMargins(28, 24, 28, 24)
        self._layout.setSpacing(4)
        self._layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        scroll_area.setWidget(content_widget)
        outer_layout.addWidget(scroll_area)

        title_label = QLabel(title)
        title_label.setStyleSheet(f"""
            color: {COLORS['text_primary']};
            font-size: {FONT_SIZE_TITLE}px;
            font-weight: 600;
        """)
        self._layout.addWidget(title_label)

        if subtitle:
            subtitle_label = QLabel(subtitle)
            subtitle_label.setStyleSheet(f"""
                color: {COLORS['text_secondary']};
                font-size: 13px;
            """)
            self._layout.addWidget(subtitle_label)
            self._layout.addSpacing(16)
        else:
            self._layout.addSpacing(20)

        # Le sottoclassi aggiungeranno qui i contenuti reali della pagina,
        # tramite self.add_content_widget(...) oppure accedendo
        # direttamente a self._layout.
        self._placeholder_label = QLabel("Contenuto in arrivo.")
        self._placeholder_label.setStyleSheet(f"""
            color: {COLORS['text_disabled']};
            font-size: 13px;
            font-style: italic;
        """)
        self._layout.addWidget(self._placeholder_label)

    def add_content_widget(self, widget: QWidget):
        """Utility per le sottoclassi: rimuove il placeholder (se ancora
        presente) e aggiunge un widget di contenuto reale alla pagina."""
        if self._placeholder_label is not None:
            self._layout.removeWidget(self._placeholder_label)
            self._placeholder_label.deleteLater()
            self._placeholder_label = None
        self._layout.addWidget(widget)
