"""Farben und Symbole der App – als Vektorgrafik gezeichnet, damit sie auf allen
Systemen gleich aussehen, scharf bleiben (HiDPI) und sich dem hellen bzw.
dunklen Farbschema anpassen."""

from __future__ import annotations

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer

import netzwerk_monitor as nm

STATUSFARBEN = {
    nm.ONLINE: "#2E9E5B",
    nm.GESTOERT: "#E0A100",
    nm.OFFLINE: "#D93B3B",
    nm.UNBEKANNT: "#8A8F98",
}

STATUSTEXT = {
    nm.ONLINE: "Online",
    nm.GESTOERT: "Gestört",
    nm.OFFLINE: "Offline",
    nm.UNBEKANNT: "Wird geprüft …",
}

# Für die Sortierung nach Status: Probleme zuerst
STATUS_RANG = {nm.OFFLINE: 0, nm.GESTOERT: 1, nm.UNBEKANNT: 2, nm.ONLINE: 3}

# Einfache Linien-Symbole (24×24), Farbe wird beim Zeichnen eingesetzt
_PFADE = {
    "hinzufuegen": '<path d="M12 5v14M5 12h14"/>',
    "bearbeiten": '<path d="M4 20h4L19 9l-4-4L4 16v4z"/><path d="M13.5 6.5l4 4"/>',
    "entfernen": '<path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3"/>',
    "pruefen": '<path d="M20 12a8 8 0 1 1-2.34-5.66"/><path d="M20 4v5h-5"/>',
    "importieren": '<path d="M12 4v11M7 10l5 5 5-5M5 20h14"/>',
    "ordner": '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
    "kopieren": '<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"/>',
    "suchen": '<circle cx="11" cy="11" r="6"/><path d="M20 20l-4.5-4.5"/>',
}

_APP_ICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
  <defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1">
    <stop offset="0" stop-color="#2F7CF6"/><stop offset="1" stop-color="#1A56C4"/>
  </linearGradient></defs>
  <rect x="3" y="3" width="58" height="58" rx="14" fill="url(#g)"/>
  <path d="M11 34h10l5-13 8 24 6-15 4 4h9" fill="none" stroke="#fff" stroke-width="5"
        stroke-linecap="round" stroke-linejoin="round"/>
</svg>"""


def dezent(widget) -> None:
    """Stellt Hinweistexte etwas zurückhaltender dar (passt sich hell/dunkel an)."""
    palette = widget.palette()
    palette.setColor(QPalette.ColorRole.WindowText, palette.color(QPalette.ColorRole.PlaceholderText))
    widget.setPalette(palette)


def statusfarbe(zustand: str) -> QColor:
    return QColor(STATUSFARBEN.get(zustand, STATUSFARBEN[nm.UNBEKANNT]))


def _svg_icon(svg: str, groessen: tuple[int, ...] = (16, 20, 24, 32, 48, 64, 128, 256),
              icon: QIcon | None = None, modus: QIcon.Mode = QIcon.Mode.Normal) -> QIcon:
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    icon = icon if icon is not None else QIcon()
    for groesse in groessen:
        pixmap = QPixmap(groesse, groesse)
        pixmap.fill(Qt.GlobalColor.transparent)
        maler = QPainter(pixmap)
        maler.setRenderHint(QPainter.RenderHint.Antialiasing)
        renderer.render(maler, QRectF(0, 0, groesse, groesse))
        maler.end()
        icon.addPixmap(pixmap, modus)
    return icon


def linien_icon(name: str, farbe: QColor, farbe_deaktiviert: QColor | None = None) -> QIcon:
    def svg(f: QColor) -> str:
        return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
                f'stroke="{f.name()}" stroke-opacity="{f.alphaF():.2f}" stroke-width="2" '
                f'stroke-linecap="round" stroke-linejoin="round">{_PFADE[name]}</svg>')
    icon = _svg_icon(svg(farbe), (16, 20, 24, 32, 48))
    if farbe_deaktiviert is not None:
        _svg_icon(svg(farbe_deaktiviert), (16, 20, 24, 32, 48), icon, QIcon.Mode.Disabled)
    return icon


def punkt_pixmap(farbe: QColor, groesse: int, faktor: float = 2.0) -> QPixmap:
    pixmap = QPixmap(round(groesse * faktor), round(groesse * faktor))
    pixmap.setDevicePixelRatio(faktor)
    pixmap.fill(Qt.GlobalColor.transparent)
    maler = QPainter(pixmap)
    maler.setRenderHint(QPainter.RenderHint.Antialiasing)
    maler.setPen(Qt.PenStyle.NoPen)
    maler.setBrush(farbe)
    maler.drawEllipse(QRectF(1, 1, groesse - 2, groesse - 2))
    maler.end()
    return pixmap


def punkt_icon(farbe: QColor, groesse: int = 12) -> QIcon:
    icon = QIcon()
    icon.addPixmap(punkt_pixmap(farbe, groesse, 1.0))
    icon.addPixmap(punkt_pixmap(farbe, groesse, 2.0))
    return icon


def app_icon() -> QIcon:
    return _svg_icon(_APP_ICON_SVG)
