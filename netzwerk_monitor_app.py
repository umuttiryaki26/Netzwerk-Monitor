#!/usr/bin/env python3
"""
Netzwerk-Monitor – Desktop-App (Linux, Windows, macOS)

Start:   python3 netzwerk_monitor_app.py
Vorher einmalig:   pip install -r requirements-app.txt
"""

import sys

try:
    from monitor_app.start import main
except ModuleNotFoundError as fehler:
    if fehler.name and fehler.name.startswith("PySide6"):
        sys.exit("Für die Desktop-App wird PySide6 benötigt:  pip install -r requirements-app.txt")
    raise

if __name__ == "__main__":
    sys.exit(main())
