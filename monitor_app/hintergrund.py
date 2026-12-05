"""Arbeit im Hintergrund erledigen, ohne die Oberfläche einzufrieren."""

from __future__ import annotations

import threading
from typing import Any, Callable

from PySide6.QtCore import QObject, Signal


class _Bote(QObject):
    fertig = Signal(object)


def im_hintergrund(aufgabe: Callable[[], Any], fertig: Callable[[Any], None], eltern: QObject) -> None:
    """Führt `aufgabe` in einem eigenen Thread aus und ruft danach `fertig(ergebnis)`
    im Oberflächen-Thread auf. Wird `eltern` vorher geschlossen, verfällt das Ergebnis."""
    bote = _Bote(eltern)
    bote.fertig.connect(fertig)
    bote.fertig.connect(bote.deleteLater)

    def ausfuehren() -> None:
        try:
            ergebnis = aufgabe()
        except Exception as fehler:  # an die Oberfläche weiterreichen statt still zu sterben
            ergebnis = fehler
        try:
            bote.fertig.emit(ergebnis)
        except RuntimeError:
            pass  # Fenster wurde inzwischen geschlossen

    threading.Thread(target=ausfuehren, daemon=True, name="hintergrund").start()
