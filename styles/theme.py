"""
theme.py
--------
Punto unico di definizione dello stile grafico dell'applicazione (dark mode).

Tenere tutti i colori e gli stylesheet qui dentro permette di:
  - cambiare l'aspetto dell'intera app modificando un solo file
  - aggiungere in futuro un tema "light" senza toccare il resto del codice
  - avere coerenza visiva tra tutte le pagine e i widget
"""

# ---------------------------------------------------------------------------
# PALETTE COLORI
# ---------------------------------------------------------------------------
# Palette pensata per una dashboard finanziaria: sfondo scuro neutro,
# accento blu/teal per gli elementi attivi, verde/rosso riservati
# esclusivamente a guadagni/perdite (buy/sell) per non creare ambiguità
# visiva con altri elementi dell'interfaccia.

COLORS = {
    "bg_primary": "#0F1117",       # sfondo principale finestra
    "bg_secondary": "#161922",     # sfondo sidebar / status bar
    "bg_elevated": "#1C2030",      # card, pannelli sopra il background
    "bg_hover": "#242938",         # hover su elementi cliccabili
    "bg_active": "#2A3142",        # voce di menu attualmente selezionata

    "border": "#2A2E3A",           # bordi sottili tra i frame

    "text_primary": "#E6E8EC",     # testo principale
    "text_secondary": "#9098A8",   # testo secondario / etichette
    "text_disabled": "#5A6072",    # testo disabilitato / placeholder

    "accent": "#4C8DFF",           # colore di accento principale (blu)
    "accent_hover": "#6BA0FF",

    "success": "#26C281",          # verde: guadagni, connessione attiva, buy
    "danger": "#E25C5C",           # rosso: perdite, errori, sell
    "warning": "#E8B339",          # giallo: avvisi, stati intermedi

    "chart_grid": "#1F2330",
}

# ---------------------------------------------------------------------------
# DIMENSIONI / METRICHE
# ---------------------------------------------------------------------------

METRICS = {
    "sidebar_width_expanded": 220,
    "sidebar_width_collapsed": 64,
    "status_bar_height": 32,
    "border_radius": 8,
    "icon_size": 20,
}

FONT_FAMILY = "Segoe UI"  # fallback gestito da Qt se non disponibile sul sistema
FONT_SIZE_NORMAL = 13
FONT_SIZE_SMALL = 11
FONT_SIZE_TITLE = 18

# Palette di colori distinti usata per le slice dei grafici a torta
# (es. composizione del portfolio). Scelta per restare leggibile su
# sfondo scuro e per avere un buon contrasto tra slice adiacenti.
PIE_CHART_PALETTE = [
    "#4C8DFF",  # blu (accent)
    "#26C281",  # verde
    "#E8B339",  # giallo
    "#E25C5C",  # rosso
    "#9B6BFF",  # viola
    "#3DC9D6",  # ciano
    "#FF8A5C",  # arancione
    "#D6549B",  # rosa
    "#7A8AA0",  # grigio-blu (riservato a "altri asset minori")
]


def get_main_stylesheet() -> str:
    """
    Restituisce lo stylesheet Qt (QSS, sintassi simile a CSS) applicato
    globalmente all'applicazione. I singoli widget potranno comunque
    avere stylesheet locali più specifici quando necessario.
    """
    c = COLORS
    return f"""
        QMainWindow {{
            background-color: {c['bg_primary']};
        }}

        QWidget {{
            color: {c['text_primary']};
            font-family: "{FONT_FAMILY}";
            font-size: {FONT_SIZE_NORMAL}px;
        }}

        QToolTip {{
            background-color: {c['bg_elevated']};
            color: {c['text_primary']};
            border: 1px solid {c['border']};
            padding: 4px;
        }}

        QScrollBar:vertical {{
            background: {c['bg_secondary']};
            width: 10px;
            margin: 0px;
        }}
        QScrollBar::handle:vertical {{
            background: {c['border']};
            border-radius: 5px;
            min-height: 20px;
        }}
        QScrollBar::handle:vertical:hover {{
            background: {c['text_disabled']};
        }}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
            height: 0px;
        }}

        QScrollBar:horizontal {{
            background: {c['bg_secondary']};
            height: 10px;
            margin: 0px;
        }}
        QScrollBar::handle:horizontal {{
            background: {c['border']};
            border-radius: 5px;
            min-width: 20px;
        }}
    """
