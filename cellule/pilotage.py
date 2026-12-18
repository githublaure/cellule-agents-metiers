"""Un seul lot supervisé. Le host workflows avance par le canal privé du lot.
Même si le host survit au client, il ne peut plus lancer Pi après fermeture.
"""
import json
import os
import secrets
import signal
import socket
import subprocess as sp
import sys
import tempfile
import threading
import time
from pathlib import Path

from .adapters.pi_cli import lire_flux, extraire_json
from .passerelle import MODELE, local, passage
from .workflow import ActionRefusee

RACINE = Path(__file__).resolve().parents[1]
APPEL, LOT, INACTIF, MAX = 120, 600, 120, 12


class Fin(Exception):
    pass


def couper(p):
    if p and p.poll() is None:
        try:
            os.killpg(p.pid, signal.SIGTERM)
            p.wait(timeout=1)
        except sp.TimeoutExpired:
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            p.wait()
        except ProcessLookupError:
            pass


class Pilote:
    def __init__(self, app):
        self.app = app
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.actif = self.pause = False
        self.ollama = self.worker = None
        self.port = None
        self.etat = "Prêt"
        self.etape = "Aucun traitement"
        self.debut = self.fin = self.chrono = 0
        self.appels = self.memoire = 0
        self.traces = []
        self.cle = ""
        self.dossier = app.db_path.parent
        self.dossier.mkdir(exist_ok=True, parents=True)

    def enregistrer(self, texte):
        with self.lock:
            ligne = {"heure": time.strftime("%Y-%m-%d %H:%M:%S"), "lot": self.cle[:8],
                     "action": texte, "appels": self.appels}
            self.traces.append(ligne)
            with (self.dossier / "pilotage.jsonl").open("a", encoding="utf-8") as f:
                print(json.dumps(ligne, ensure_ascii=False), file=f)

    def vivant(self):
        return bool(self.ollama and self.ollama.poll() is None)

    def vue(self):
        with self.lock:
            t = time.monotonic()
            return dict(actif=self.actif, pause=self.pause, serveur=self.vivant(),
                        etat=self.etat, etape=self.etape, appels=self.appels, modele=MODELE,
                        secondes=int((self.fin or t)-self.debut) if self.debut else 0,
                        agent_s=int(t-self.chrono) if self.chrono else None,
                        memoire=self.memoire, journal=self.traces[-15:])

    def commande(self, action):
        with self.lock:
            if action == "demarrer":
                if self.actif or self.vivant():
                    raise ActionRefusee("Un lot ou son serveur est encore actif.")
                if (RACINE / "evaluation").exists() or (RACINE / "tests").exists():
                    raise ActionRefusee("Utilisez copie-demo dans un dossier séparé.")
                with self.app.cellule() as c:
                    if c.db.un("SELECT 1 FROM cases"):
                        raise ActionRefusee("Lot déjà chargé. Exportez puis réinitialisez ou créez une autre copie.")
                self.cle = secrets.token_hex(16)
                self.debut, self.fin = time.monotonic(), 0
                self.pause = False
                self.appels = self.memoire = 0
                self.essais, self.derniers, self.scores = {}, {}, {}
                self.stop.clear()
                self.etat, self.etape = "Démarrage", "Serveur IA privé"
                self.enregistrer("Démarrage")
                self.actif = True
                self.worker = threading.Thread(target=self.executer, daemon=True)
                self.worker.start()
            elif action in ("urgence", "eteindre"):
                self.stop.set()
                if self.actif:
                    self.etat = "Arrêt en cours"
                elif self.vivant():
                    couper(self.ollama)
                    self.memoire = 0
                self.enregistrer("Arrêt demandé" if action == "urgence" else "Extinction du serveur privé")
            elif action in ("pause", "reprendre") and self.actif and not self.stop.is_set():
                self.pause = action == "pause"
                self.etat = "Pause demandée" if self.pause else "En cours"
                self.enregistrer(self.etat)
            else:
                raise ActionRefusee("Commande indisponible")
            return self.vue()

    def verifier(self):
        if self.stop.is_set():
            raise Fin("Arrêt demandé")
        if time.monotonic()-self.debut >= LOT:
            raise Fin("Limite de 10 minutes atteinte, pauses incluses")

    def attendre(self):
        while True:
            self.verifier()
            with self.lock:
                if not self.pause:
                    self.etat = "En cours"
                    return
                self.etat = "Suspendu"
            self.stop.wait(.15)

    def lancer(self, cmd, limite, cwd, env):
        self.verifier()
        debut = time.monotonic()
        p = sp.Popen(cmd, cwd=cwd, env=env, stdin=sp.DEVNULL, stdout=sp.PIPE,
                     stderr=sp.PIPE, text=True, start_new_session=True)
        try:
            while True:
                self.verifier()
                if time.monotonic()-debut >= limite:
                    raise Fin(f"Délai de {limite} s dépassé")
                try:
                    out, err = p.communicate(timeout=.15)
                    if p.returncode:
                        raise Fin(f"{Path(cmd[0]).name} a échoué (code {p.returncode})")
                    return out
                except sp.TimeoutExpired:
                    continue
        finally:
            couper(p)

    def serveur_ia(self):
        with socket.socket() as test:
            test.bind(("127.0.0.1", 0))
            self.port = test.getsockname()[1]
        env = dict(PATH=os.environ["PATH"], HOME=str(Path.home()), OLLAMA_NO_CLOUD="1",
                   OLLAMA_HOST=f"127.0.0.1:{self.port}", OLLAMA_KEEP_ALIVE="2m",
                   OLLAMA_CONTEXT_LENGTH="32768", OLLAMA_NUM_PARALLEL="1")
        self.ollama = sp.Popen(["ollama", "serve"], env=env, stdin=sp.DEVNULL,
                               stdout=sp.DEVNULL, stderr=sp.DEVNULL, start_new_session=True)
        for _ in range(60):
            self.verifier()
            if not self.vivant():
                raise Fin("Démarrage Ollama impossible")
            try:
                models = local(self.port, "/api/tags")["models"]
                if not any(m["name"] == MODELE and m.get("size") and not m.get("remote_host")
                           and not m.get("remote_model") for m in models):
                    raise Fin("qwen3:8b absent du stockage local. Aucun téléchargement.")
                return
            except OSError:
                self.stop.wait(.15)
        raise Fin("Serveur IA inaccessible")

    def reserver(self):
        with self.lock:
            if time.monotonic()-self.debut >= LOT or self.appels >= MAX or self.stop.is_set() or not self.vivant():
                return False
            self.appels += 1
            self.enregistrer("Requête locale · " + self.etape)
            return True

    def agent(self, role, dossier, prompt, schema):
        ident = (role, dossier)
        if role not in ("analyse", "juge") or dossier not in ("DOS-F002", "DOS-F003", "DOS-F004"):
            raise Fin("Rôle ou dossier non autorisé")
        if self.essais.get(ident, 0) >= 2 or self.appels >= MAX:
            raise Fin("Plafond de tentatives atteint")
        self.essais[ident] = self.essais.get(ident, 0) + 1
        self.etape = f"{dossier} · {role} · essai {self.essais[ident]}/2"
        self.chrono = time.monotonic()
        avant = self.appels
        with tempfile.TemporaryDirectory() as tmp, passage(self.port, json.loads(schema), self.reserver) as config:
            Path(tmp, "models.json").write_text(json.dumps(config))
            Path(tmp, "settings.json").write_text('{"retry":{"enabled":false}}')
            env = dict(PATH=os.environ["PATH"], HOME=tmp, PI_OFFLINE="1",
                       PI_CODING_AGENT_DIR=tmp, NO_PROXY="127.0.0.1,localhost", LANG="en_US.UTF-8")
            cmd = ["pi", "--provider", "ollama", "--model", MODELE, "--mode", "json",
                   "--no-session", "--no-tools", "--no-extensions", "--no-context-files",
                   "-p", prompt + "\nRéponds uniquement en JSON selon le schéma " + schema + " /no_think"]
            flux = lire_flux(self.lancer(cmd, APPEL, tmp, env))
        if self.appels != avant + 1:
            raise Fin("Pi n’a pas utilisé la passerelle locale")
        duree = time.monotonic()-self.chrono
        self.chrono = 0
        try:
            self.memoire = sum(m["size"] for m in local(self.port, "/api/ps")["models"])
        except (OSError, KeyError):
            self.memoire = 0
        self.enregistrer(f"{self.etape} · {duree:.1f} s · {(flux.usage or {}).get('output','?')} jetons sortants")
        try:
            valeur = extraire_json(flux.texte)
            if not isinstance(valeur, dict) or flux.stop_reason != "stop":
                raise ValueError()
        except ValueError:
            valeur = {"error": "Réponse incomplète ou illisible"}
        return self.comparer(ident, valeur)

    def comparer(self, ident, valeur):
        dossier, role = ident[1], ident[0]
        if self.derniers.get(ident) == valeur:
            raise Fin(f"Deux réponses identiques pour {dossier} · {role}")
        self.derniers[ident] = valeur
        return valeur

    def traiter(self, mots):
        self.attendre()
        action, *params = mots
        if action == "agent":
            return self.agent(*params)
        if action not in ("charger", "controler", "prompt", "prompt-juge", "note-ia", "jugement", "bilan"):
            raise Fin("Étape inconnue")
        self.etape = action
        if action in ("note-ia", "jugement"):
            params += ["--modele", "ollama/" + MODELE]
        cmd = [sys.executable, "cellule_cli.py", "--db", str(self.app.db_path.resolve()),
               "--source", "workflows", action, *params]
        data = json.loads(self.lancer(cmd, 30, RACINE, dict(os.environ, CELLULE_PILOTE="1")))
        if not data.get("ok") and action != "jugement":
            raise Fin(data.get("message", "Opération refusée"))
        if action == "jugement":
            self.scores[self.cas] = bool(data.get("ok") and data.get("passe"))
            self.enregistrer(self.cas + " · juge · " + (data.get("score_texte") or "avis absent"))
        if action == "note-ia":
            self.cas = params[0]
            self.scores[self.cas] = False
            self.enregistrer(f"{params[0]} · note {data['status']}")
        return data

    def workflow(self, canal):
        env = {**os.environ, "PI_OFFLINE": "1", "npm_config_offline": "true"}
        cmd = ["workflows", "controle-factures", "--pilotage", self.cle + "-" + str(canal.getsockname()[1])]
        fini = False
        with (self.dossier / "workflows.log").open("a") as log:
            p = sp.Popen(cmd, env=env, cwd=RACINE, start_new_session=True,
                         stdin=sp.DEVNULL, stdout=log, stderr=log)
            try:
                while p.poll() is None:
                    self.verifier()
                    try:
                        lien, _ = canal.accept()
                    except socket.timeout:
                        continue
                    with lien:
                        lien.settimeout(3)
                        with lien.makefile("rb") as f:
                            mots = json.loads(f.read(256000))
                        if not isinstance(mots, list) or not mots or mots.pop(0) != self.cle:
                            continue
                        data = self.traiter(mots)
                        lien.sendall(json.dumps(data).encode())
                        fini = mots[0] == "bilan"
                if not fini or p.returncode:
                    raise Fin(f"Workflow interrompu (code {p.returncode}). Voir var/workflows.log")
            finally:
                couper(p)

    def executer(self):
        ok = False
        message = "Interruption"
        try:
            with socket.socket() as serveur:
                serveur.bind(("127.0.0.1", 0))
                serveur.listen(1)
                serveur.settimeout(.15)
                self.serveur_ia()
                self.workflow(serveur)
                self.verifier()
                ok = True
                nb = sum(self.scores.values())
                message = f"{nb}/3 avis favorables · suite dans Dossiers"
        except Fin as exc:
            message = str(exc)
        except Exception as exc:
            message = f"Arrêt · {type(exc).__name__} · {str(exc)[:120]}"
        finally:
            with self.lock:
                self.fin, self.chrono = time.monotonic(), 0
                if not ok or self.stop.is_set():
                    couper(self.ollama)
                    self.memoire = 0
                self.actif = self.pause = False
                self.etat = "Terminé" if ok else "Interrompu"
                self.etape = message
                self.enregistrer(message)
                instance = self.ollama
        if ok:
            self.stop.wait(INACTIF)
            with self.lock:
                if instance is self.ollama:
                    couper(instance)
                    self.memoire = 0

    def fermer(self):
        self.stop.set()
        if self.worker:
            self.worker.join(timeout=6)
        couper(self.ollama)
