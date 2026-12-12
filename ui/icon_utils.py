"""
icon_utils.py
-------------
Funzioni di supporto per caricare le icone SVG presenti in resources/icons
e colorarle dinamicamente.

I file SVG usano `stroke="currentColor"`: questo ci permette di sostituire
"currentColor" con il colore esadecimale desiderato a runtime, ottenendo
così la stessa icona in colori diversi (es. grigio quando inattiva,
bianco/blu quando selezionata) senza dover duplicare i file.
"""

import os
from PySide6.QtCore import QByteArray
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtCore import QSize
from PySide6.QtGui import QPainter

ICONS_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "resources",
    "icons",
)


def load_colored_icon(icon_name: str, color: str, size: int = 20) -> QIcon:
    """
    Carica un'icona SVG dalla cartella resources/icons, sostituisce
    "currentColor" con il colore indicato e la renderizza come QIcon
    della dimensione richiesta.

    Parametri:
        icon_name: nome del file, es. "dashboard.svg"
        color: colore esadecimale, es. "#9098A8"
        size: lato in pixel dell'icona quadrata risultante
    """
    path = os.path.join(ICONS_DIR, icon_name)

    with open(path, "r", encoding="utf-8") as f:
        svg_data = f.read()

    svg_data = svg_data.replace("currentColor", color)

    renderer = QSvgRenderer(QByteArray(svg_data.encode("utf-8")))

    pixmap = QPixmap(QSize(size, size))
    pixmap.fill(0)  # trasparente

    painter = QPainter(pixmap)
    renderer.render(painter)
    painter.end()

    return QIcon(pixmap)
