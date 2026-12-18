"""Serveur web local (bibliothèque standard uniquement) : API JSON + page de l'application.

Écoute sur 127.0.0.1 par défaut. Chaque requête ouvre sa propre connexion SQLite.
Un appel Pi tourne dans un fil séparé : l'interface reste utilisable et l'état
« en cours » affiché est réel (enregistré en base).
"""

from __future__ import annotations

import json
import mimetypes
import re
import secrets
import threading
import time
import traceback
from http.cookies import CookieError, SimpleCookie
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from .adapters import pi_cli
from .storage import maintenant
from .workflow import ActionRefusee, Cellule

WEB = Path(__file__).resolve().parent.parent / "web"
FICHIERS_WEB = {"/": "index.html", "/index.html": "index.html", "/app.css": "app.css", "/app.js": "app.js",
                "/pilotage.js": "pilotage.js", "/bureau.js": "bureau.js", "/schema.png": "schema-corpo-achats-finance.png"}
IMAGE_BUREAU = re.compile(r"/bureau/([a-z0-9\-]+\.(?:png|json))")
MODES = {"DETERMINISTE", "PI"}


REFUS_PUBLIC = "Mode Pi désactivé dans la version en ligne : les explications viennent des règles."


class Application:
    def __init__(self, db_path, data_dir, public=False):
        self.db_path = Path(db_path)
        self.data_dir = Path(data_dir)
        self.public = bool(public)
        self.pilote = None
        self._verrou_pi = threading.Lock()
        with self.cellule() as c:
            c.nettoyer_appels_pi_orphelins()

    def cellule(self, source="app"):
        return _Ouverte(Cellule(self.db_path, self.data_dir, source))

    # Configuration et état de Pi, conservés en base
    def config_pi(self, c) -> dict:
        return c.db.lire_meta("pi_config", {}) or {}

    def etat_pi(self, c) -> dict:
        return {
            "public": self.public,
            "pilotage": self.pilote is not None,
            "mode": "DETERMINISTE" if self.public else c.db.lire_meta("mode", "DETERMINISTE"),
            "config": self.config_pi(c),
            "detection": c.db.lire_meta("pi_detection"),
            "dernier_appel": c.dernier_appel_pi(),
            "en_cours": bool(c.db.un("SELECT 1 FROM notes WHERE mode = 'PI' AND status = 'EN_COURS'")),
        }

    def lancer_pi(self, case_id) -> dict:
        if self.public:
            raise ActionRefusee(REFUS_PUBLIC)
        if not self._verrou_pi.acquire(blocking=False):
            raise ActionRefusee("Un appel Pi est déjà en cours : une demande à la fois.")
        try:
            with self.cellule("app pi") as c:
                config = pi_cli.PiConfig.depuis(self.config_pi(c))
                if not config.modele:
                    raise ActionRefusee("Mode Pi : choisissez d’abord un fournisseur et un modèle, puis « Vérifier Pi ».")
                prep = c.preparer_note_pi(case_id)
        except Exception:
            self._verrou_pi.release()
            raise

        def travail():
            try:
                issue = pi_cli.expliquer(prep["result"], prep["facture"], config)
            except Exception as exc:  # l'adaptateur ne doit pas lever, mais on ne laisse jamais un appel « en cours »
                issue = {"status": "ERREUR", "note": None, "errors": [f"Erreur interne de l’adaptateur : {exc}"], "meta": {}}
            try:
                with self.cellule("app pi") as c2:
                    c2.enregistrer_note_pi(prep["note_pk"], issue)
            finally:
                self._verrou_pi.release()

        threading.Thread(target=travail, name=f"pi-{case_id}", daemon=True).start()
        return {"status": "EN_COURS", "note_pk": prep["note_pk"]}


class Sessions:
    """Version en ligne : une base de démonstration par visiteur, repérée par un cookie.

    Chaque visiteur a sa propre démo et ne voit pas les clics des autres.
    Les démos inactives depuis `duree` secondes sont effacées. Mode Pi toujours désactivé.
    """

    COOKIE = "cellule_sid"

    def __init__(self, dossier, data_dir, max_sessions=200, duree=4 * 3600, secure=True):
        self.dossier = Path(dossier)
        self.dossier.mkdir(parents=True, exist_ok=True)
        self.data_dir = Path(data_dir)
        self.max_sessions = max_sessions
        self.duree = duree
        self.secure = secure
        self._apps = {}
        self._verrou = threading.Lock()

    def _lire_sid(self, entete):
        if not entete:
            return None
        try:
            morsel = SimpleCookie(entete).get(self.COOKIE)
        except CookieError:
            return None
        sid = morsel.value if morsel else None
        return sid if sid and re.fullmatch(r"[0-9a-f]{32}", sid) else None

    def _effacer(self, sid):
        self._apps.pop(sid, None)
        for suffixe in ("", "-wal", "-shm"):
            try:
                (self.dossier / f"{sid}.sqlite{suffixe}").unlink()
            except FileNotFoundError:
                pass

    def obtenir(self, entete_cookie):
        """Renvoie (application du visiteur, sid à poser en cookie ou None)."""
        sid = self._lire_sid(entete_cookie)
        nouveau = None
        with self._verrou:
            limite = time.time() - self.duree
            for vieux in [k for k, (_, t) in self._apps.items() if t < limite]:
                self._effacer(vieux)
            if sid not in self._apps:
                if sid is None:
                    sid = nouveau = secrets.token_hex(16)
                while len(self._apps) >= self.max_sessions:
                    self._effacer(min(self._apps, key=lambda k: self._apps[k][1]))
                self._apps[sid] = [Application(self.dossier / f"{sid}.sqlite", self.data_dir, public=True), 0]
            self._apps[sid][1] = time.time()
            return self._apps[sid][0], nouveau

    def entete_cookie(self, sid):
        attributs = f"{self.COOKIE}={sid}; Path=/; HttpOnly; SameSite=Lax; Max-Age={self.duree}"
        return attributs + ("; Secure" if self.secure else "")


class _Ouverte:
    def __init__(self, c):
        self.c = c

    def __enter__(self):
        return self.c

    def __exit__(self, *exc):
        self.c.close()
        return False


def creer_serveur(source, hote="127.0.0.1", port=8765) -> ThreadingHTTPServer:
    """`source` : une Application (poste local) ou des Sessions (version en ligne, une démo par visiteur)."""

    pilote = source.pilote if isinstance(source, Application) and not source.public and hote == "127.0.0.1" else None
    if isinstance(source, Application) and source.pilote and pilote is None:
        raise ValueError("Pilotage réservé au poste local")
    mutations = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        server_version = "CelluleAgentsMetiers/0.1"
        _cookie = None

        def _app(self):
            if isinstance(source, Sessions):
                app, nouveau = source.obtenir(self.headers.get("Cookie"))
                self._cookie = source.entete_cookie(nouveau) if nouveau else None
                return app
            return source

        def _entetes_communs(self):
            if self._cookie:
                self.send_header("Set-Cookie", self._cookie)
            if isinstance(source, Sessions):
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Referrer-Policy", "no-referrer")

        def log_message(self, fmt, *args):  # journal console sobre
            if not self.path.startswith(("/api/etat", "/api/bureau?", "/api/pilotage")):
                super().log_message(fmt, *args)

        # ── réponses ──
        def _json(self, code, data, nom_fichier=None):
            corps = json.dumps(data, ensure_ascii=False, indent=1 if nom_fichier else None).encode("utf-8")
            self.send_response(code)
            self._entetes_communs()
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            if nom_fichier:
                self.send_header("Content-Disposition", f'attachment; filename="{nom_fichier}"')
            self.send_header("Content-Length", str(len(corps)))
            self.end_headers()
            self.wfile.write(corps)

        def _fichier(self, nom):
            chemin = WEB / nom
            if not chemin.is_file():
                chemin = Path(__file__).resolve().parent.parent / "docs" / nom
            if not chemin.is_file():
                return self._json(404, {"ok": False, "message": "Introuvable"})
            corps = chemin.read_bytes()
            self.send_response(200)
            self._entetes_communs()
            type_ = mimetypes.guess_type(nom)[0] or "application/octet-stream"
            self.send_header("Content-Type", type_ + ("; charset=utf-8" if type_.startswith("text/") or nom.endswith(".js") else ""))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(corps)))
            self.end_headers()
            self.wfile.write(corps)

        def _corps(self) -> dict:
            n = int(self.headers.get("Content-Length") or 0)
            if not n:
                return {}
            try:
                data = json.loads(self.rfile.read(n).decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                raise ActionRefusee("Requête illisible.")
            if not isinstance(data, dict):
                raise ActionRefusee("Requête illisible.")
            return data

        def _executer(self, fonction):
            try:
                resultat = fonction()
                self._json(200, {"ok": True, **(resultat or {})})
            except ActionRefusee as exc:
                self._json(409, {"ok": False, "message": str(exc)})
            except FileNotFoundError as exc:
                self._json(404, {"ok": False, "message": f"Fichier introuvable : {exc.filename}"})
            except Exception as exc:  # erreur technique : affichée, jamais transformée en anomalie métier
                traceback.print_exc()
                self._json(500, {"ok": False, "message": f"Erreur technique : {exc}"})

        # ── GET ──
        def do_GET(self):
            url = urlparse(self.path)
            chemin, qs = url.path, parse_qs(url.query)
            app = self._app()
            if chemin == "/api/pilotage" and pilote:
                return self._json(200, pilote.vue())
            if chemin in FICHIERS_WEB:
                return self._fichier(FICHIERS_WEB[chemin])
            m = IMAGE_BUREAU.fullmatch(chemin)
            if m:
                return self._fichier("bureau/" + m.group(1))
            if chemin == "/api/etat":
                def f():
                    with app.cellule() as c:
                        return {"etat": c.etat(), "pi": app.etat_pi(c)}
                return self._executer(f)
            m = re.fullmatch(r"/api/dossiers/([A-Za-z0-9_\-]+)", chemin)
            if m:
                def f():
                    with app.cellule() as c:
                        return {"dossier": c.dossier(m.group(1))}
                return self._executer(f)
            if chemin == "/api/bureau":
                def f():
                    depuis = (qs.get("depuis") or ["0"])[0]
                    with app.cellule() as c:
                        return {"evenements": c.evenements_depuis(int(depuis) if depuis.isdigit() else 0)}
                return self._executer(f)
            if chemin == "/api/journal":
                def f():
                    with app.cellule() as c:
                        return {"evenements": c.journal((qs.get("dossier") or [None])[0]), "appels_pi": c.appels_pi()}
                return self._executer(f)
            if chemin == "/api/export/lot":
                try:
                    with app.cellule() as c:
                        data = c.export_lot()
                    return self._json(200, data, nom_fichier=f"export-lot-{maintenant()[:19].replace(':', '')}.json")
                except Exception as exc:
                    return self._json(500, {"ok": False, "message": str(exc)})
            m = re.fullmatch(r"/api/export/dossier/([A-Za-z0-9_\-]+)", chemin)
            if m:
                try:
                    with app.cellule() as c:
                        data = c.export_dossier(m.group(1))
                    return self._json(200, data, nom_fichier=f"export-{m.group(1)}.json")
                except ActionRefusee as exc:
                    return self._json(404, {"ok": False, "message": str(exc)})
            self._json(404, {"ok": False, "message": "Introuvable"})

        # ── POST ──
        def do_POST(self):
            if not pilote:
                return self._post()
            attendu = f"127.0.0.1:{self.server.server_port}"
            if (self.headers.get("Host") != attendu or self.headers.get("Origin") != "http://" + attendu
                    or self.headers.get_content_type() != "application/json"):
                return self._json(403, {"ok": False, "message": "Origine locale requise"})
            self.connection.settimeout(4)
            try:
                if not 0 <= int(self.headers.get("Content-Length", 0)) <= 65536:
                    raise ValueError()
                corps = self._corps()
            except (ValueError, ActionRefusee, OSError):
                return self._json(400, {"ok": False, "message": "Corps invalide"})
            route = unquote(urlparse(self.path).path)
            if route == "/api/pilotage":
                action = corps.get("action")
                if action != "demarrer":
                    return self._executer(lambda: pilote.commande(action))
                with mutations:
                    return self._executer(lambda: pilote.commande(action))
            if route.startswith("/api/pi/") or route == "/api/mode" or (
                    route.endswith("/expliquer") and str(corps.get("mode")).upper() == "PI"):
                return self._json(403, {"ok": False, "message": "Seul le lancement local supervisé est actif."})
            with mutations:
                if pilote.vue()["actif"]:
                    return self._json(409, {"ok": False, "message": "Traitement en cours. Consultez Le bureau."})
                return self._post(corps)

        def _post(self, donnees=None):
            chemin = unquote(urlparse(self.path).path)
            app = self._app()
            try:
                corps = self._corps() if donnees is None else donnees
            except ActionRefusee as exc:
                return self._json(400, {"ok": False, "message": str(exc)})

            def avec(fonction):
                def f():
                    # chaque événement garde la route qui l'a déclenché, par ex. « app lancer-controles »
                    with app.cellule("app " + chemin.removeprefix("/api/")) as c:
                        return fonction(c)
                return self._executer(f)

            if chemin == "/api/charger-jeu":
                return avec(lambda c: {"bilan": c.charger_jeu()})
            if chemin == "/api/lancer-controles":
                return avec(lambda c: {"bilan": c.lancer_controles()})
            if chemin == "/api/reimporter":
                return avec(lambda c: {"bilan": c.reimporter(corps.get("document_id") or "F001")})
            if chemin == "/api/complement-f005":
                return avec(lambda c: {"bilan": c.ajouter_complement()})
            m = re.fullmatch(r"/api/associations/([A-Za-z0-9_\-]+)/confirmer", chemin)
            if m:
                return avec(lambda c: {"association": c.confirmer_association(m.group(1), corps.get("auteur"))})
            m = re.fullmatch(r"/api/dossiers/([A-Za-z0-9_\-]+)/(reprendre|decision|expliquer)", chemin)
            if m:
                case_id, action = m.groups()
                if action == "reprendre":
                    return avec(lambda c: c.reprendre_dossier(case_id))
                if action == "decision":
                    return avec(lambda c: {"decision": c.enregistrer_decision(case_id, corps.get("action"), corps.get("auteur"),
                                                                                corps.get("commentaire"))})
                mode = (corps.get("mode") or "REGLES").upper()
                if mode == "PI":
                    return self._executer(lambda: {"pi": app.lancer_pi(case_id)})
                return avec(lambda c: {"note": c.expliquer_par_regles(case_id)})
            if app.public and (chemin.startswith("/api/pi/") or (chemin == "/api/mode" and (corps.get("mode") or "").upper() == "PI")):
                return self._json(403, {"ok": False, "message": REFUS_PUBLIC})
            if chemin == "/api/mode":
                mode = (corps.get("mode") or "").upper()
                if mode not in MODES:
                    return self._json(400, {"ok": False, "message": "Mode inconnu."})
                return avec(lambda c: (c.db.ecrire_meta("mode", mode), {"mode": mode})[1])
            if chemin == "/api/pi/config":
                def f(c):
                    cfg = {k: str(corps.get(k) or "").strip() for k in ("binaire", "fournisseur", "modele", "reflexion", "extension")}
                    c.db.ecrire_meta("pi_config", cfg)
                    return {"config": cfg}
                return avec(f)
            if chemin == "/api/pi/verifier":
                def f(c):
                    cfg = pi_cli.PiConfig.depuis(app.config_pi(c))
                    d = pi_cli.detection_en_dict(pi_cli.detecter(cfg.binaire))
                    c.db.ecrire_meta("pi_detection", d)
                    return {"detection": d}
                return avec(f)
            if chemin == "/api/reinitialiser":
                if corps.get("confirmation") != "REINITIALISER":
                    return self._json(400, {"ok": False, "message": "Confirmation manquante."})
                if app._verrou_pi.locked():
                    return self._json(409, {"ok": False, "message": "Un appel Pi est en cours : attendez sa fin."})
                return avec(lambda c: (c.reinitialiser(), {})[1])
            self._json(404, {"ok": False, "message": "Introuvable"})

    serveur = ThreadingHTTPServer((hote, port), Handler)
    serveur.daemon_threads = True
    return serveur
