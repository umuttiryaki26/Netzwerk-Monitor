"""Start mit:  python3 -m monitor_app  (aus dem Projektordner)"""

import sys

try:
    from .start import main
except ModuleNotFoundError as fehler:
    if fehler.name and fehler.name.startswith("PySide6"):
        sys.exit("Für die Desktop-App wird PySide6 benötigt:  pip install -r requirements-app.txt")
    raise

sys.exit(main())
