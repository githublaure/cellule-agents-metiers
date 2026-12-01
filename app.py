"""Cellule d'agents métiers · démonstration Achats & Finance (données fictives).

Lancement :  python3 app.py            (macOS / Linux)
             py app.py                 (Windows)
Puis ouvrir  http://127.0.0.1:8765

Aucune dépendance : bibliothèque standard Python 3.9 ou plus.
"""

from __future__ import annotations

import argparse
import os
import sys
import threading
import webbrowser
from pathlib import Path

RACINE = Path(__file__).resolve().parent
sys.path.insert(0, str(RACINE))

from cellule.server import Application, creer_serveur  # noqa: E402


def main(argv=None):
    p = argparse.ArgumentParser(description="Cellule d'agents métiers · démonstration locale")
    p.add_argument("--port", type=int, default=int(os.environ.get("CELLULE_PORT") or 8765), help="Port d'écoute")
    p.add_argument("--host", default=os.environ.get("CELLULE_HOST", "127.0.0.1"), help="Adresse d'écoute")
    p.add_argument("--db", default=os.environ.get("CELLULE_DB", str(RACINE / "var" / "cellule-demo.sqlite")),
                   help="Base SQLite de démonstration")
    p.add_argument("--data", default=str(RACINE / "donnees"), help="Dossier des données fictives")
    p.add_argument("--no-browser", action="store_true", help="Ne pas ouvrir le navigateur")
    args = p.parse_args(argv)

    if sys.version_info < (3, 9):
        sys.exit("Python 3.9 ou plus est nécessaire.")

    serveur = creer_serveur(Application(args.db, args.data), args.host, args.port)
    url = f"http://{'127.0.0.1' if args.host in ('0.0.0.0', '') else args.host}:{args.port}"
    print(f"Cellule d'agents métiers prête : {url}", flush=True)
    print(f"Base de démonstration : {args.db}")
    print("Arrêt : Ctrl+C", flush=True)
    if not args.no_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        serveur.serve_forever()
    except KeyboardInterrupt:
        print("\nArrêt demandé.")
    finally:
        serveur.server_close()


if __name__ == "__main__":
    main()
