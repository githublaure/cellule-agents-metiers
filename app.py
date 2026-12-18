"""Cellule d'agents métiers · démonstration Achats & Finance (données fictives).

Lancement :  python3 app.py            (macOS / Linux)
             py app.py                 (Windows)
Puis ouvrir  http://127.0.0.1:8765

Aucune dépendance : bibliothèque standard Python 3.9 ou plus.
"""

from __future__ import annotations

import argparse
import os
import signal
import sys
import threading
import webbrowser
from pathlib import Path

RACINE = Path(__file__).resolve().parent
sys.path.insert(0, str(RACINE))

from cellule.server import Application, Sessions, creer_serveur  # noqa: E402


def main(argv=None):
    p = argparse.ArgumentParser(description="Cellule d'agents métiers · démonstration locale")
    p.add_argument("--port", type=int, default=int(os.environ.get("PORT") or os.environ.get("CELLULE_PORT") or 8765),
                   help="Port d'écoute (variable PORT de Cloud Run reconnue)")
    p.add_argument("--host", default=os.environ.get("CELLULE_HOST"),
                   help="Adresse d'écoute (127.0.0.1 par défaut, 0.0.0.0 en version en ligne)")
    p.add_argument("--public", action="store_true", default=os.environ.get("CELLULE_PUBLIC") == "1",
                   help="Version en ligne : une démo par visiteur, mode Pi désactivé")
    p.add_argument("--sessions", default=os.environ.get("CELLULE_SESSIONS", "/tmp/cellule-sessions"),
                   help="Dossier des bases par visiteur (version en ligne)")
    p.add_argument("--insecure-cookie", action="store_true", help="Cookie sans Secure, pour tester la version en ligne en http local")
    p.add_argument("--db", default=os.environ.get("CELLULE_DB", str(RACINE / "var" / "cellule-demo.sqlite")),
                   help="Base SQLite de démonstration")
    p.add_argument("--data", default=str(RACINE / "donnees"), help="Dossier des données fictives")
    p.add_argument("--no-browser", action="store_true", help="Ne pas ouvrir le navigateur")
    p.add_argument("--pilotage", action="store_true", help="Bureau local supervisé, dans une copie-demo")
    args = p.parse_args(argv)
    if args.pilotage and (args.public or args.host not in (None, "127.0.0.1") or os.name != "posix"
                          or Path(args.db).resolve() != RACINE / "var" / "cellule-demo.sqlite"
                          or Path(args.data).resolve() != RACINE / "donnees"
                          or (RACINE / "evaluation").exists() or (RACINE / "tests").exists()):
        p.error("--pilotage requiert une copie-demo locale sur macOS/Linux avec base et données par défaut.")

    if sys.version_info < (3, 9):
        sys.exit("Python 3.9 ou plus est nécessaire.")

    if args.public:
        hote = args.host or "0.0.0.0"
        source = Sessions(args.sessions, args.data, secure=not args.insecure_cookie)
    else:
        hote = args.host or "127.0.0.1"
        source = Application(args.db, args.data)
    if args.pilotage:
        from cellule.pilotage import Pilote
        source.pilote = Pilote(source)
        def interruption(*_):
            raise KeyboardInterrupt
        for sig in (signal.SIGTERM, signal.SIGHUP):
            signal.signal(sig, interruption)
    serveur = creer_serveur(source, hote, args.port)
    url = f"http://{'127.0.0.1' if hote in ('0.0.0.0', '') else hote}:{args.port}"
    print(f"Cellule d'agents métiers prête : {url}", flush=True)
    if args.public:
        print(f"Version en ligne : une démo par visiteur dans {args.sessions}, mode Pi désactivé", flush=True)
    else:
        print(f"Base de démonstration : {args.db}")
    print("Arrêt : Ctrl+C", flush=True)
    if not args.no_browser and not args.public:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        serveur.serve_forever()
    except KeyboardInterrupt:
        print("\nArrêt demandé.")
    finally:
        if args.pilotage:
            source.pilote.fermer()
        serveur.server_close()


if __name__ == "__main__":
    main()
