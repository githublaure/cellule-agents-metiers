"""Contrôles du bureau sans installation de Pi ou d'Ollama."""
import http.client
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

from cellule.pilotage import Pilote, Fin, LOT, MAX
from cellule.passerelle import passage
from cellule.server import Application, creer_serveur
from cellule.workflow import ActionRefusee


class GardeFous(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.app = Application(Path(tmp.name)/"test.sqlite", Path("donnees"))
        self.p = self.app.pilote = Pilote(self.app)
        self.p.debut = time.monotonic()
        self.p.actif = True

    def test_plafond_requetes_et_temps(self):
        with patch.object(self.p, "vivant", return_value=True):
            for _ in range(MAX):
                self.assertTrue(self.p.reserver())
            self.assertFalse(self.p.reserver())
            self.p.appels = 0
            self.p.debut -= LOT
            self.assertFalse(self.p.reserver())
            with self.assertRaises(Fin):
                self.p.verifier()

    def test_pause_reprise_urgence_et_double_depart(self):
        with self.assertRaises(ActionRefusee):
            self.p.commande("demarrer")
        self.p.commande("pause")
        t = threading.Thread(target=self.p.attendre, daemon=True)
        t.start()
        t.join(.2)
        self.assertTrue(t.is_alive())
        self.p.commande("reprendre")
        t.join(1)
        self.assertFalse(t.is_alive())
        self.p.commande("urgence")
        with self.assertRaises(Fin):
            self.p.attendre()
        self.assertIn("Arrêt demandé", (self.p.dossier/"pilotage.jsonl").read_text())

    def test_repetition_et_limite_par_dossier(self):
        self.p.derniers = {}
        ident = ("juge", "DOS-F002")
        self.p.comparer(ident, {"a": 1, "b": 2})
        self.p.comparer(("juge", "DOS-F003"), {"a": 1, "b": 2})
        with self.assertRaises(Fin):
            self.p.comparer(ident, {"b": 2, "a": 1})
        self.p.essais = {ident: 2}
        with self.assertRaises(Fin):
            self.p.agent(*ident, "", "{}")

    @unittest.skipUnless(os.name == "posix", "processus POSIX")
    def test_delai_processus(self):
        with self.assertRaisesRegex(Fin, "Délai"):
            self.p.lancer([sys.executable, "-c", "import time; time.sleep(8)"],
                          .1, self.p.dossier, os.environ)

    def test_frontiere_locale(self):
        with self.assertRaises(ValueError):
            creer_serveur(self.app, "0.0.0.0", 0)
        with creer_serveur(self.app, "127.0.0.1", 0) as srv:
            threading.Thread(target=srv.serve_forever, args=(.05,), daemon=True).start()
            try:
                for route, origine, attendu in [("pilotage", "https://example.org", 403),
                                                ("mode", None, 403), ("charger-jeu", None, 409),
                                                ("pilotage", None, 200)]:
                    c = http.client.HTTPConnection("127.0.0.1", srv.server_port, timeout=3)
                    c.request("POST", "/api/"+route, '{"action":"urgence"}',
                              {"Origin": origine or f"http://127.0.0.1:{srv.server_port}",
                               "Content-Type": "application/json"})
                    r = c.getresponse()
                    r.read()
                    c.close()
                    self.assertEqual(r.status, attendu)
            finally:
                srv.shutdown()

    def test_passerelle_refuse_autres_modeles_et_rejeu(self):
        appels = []
        with passage(0, {}, lambda: appels.append(1)) as cfg:
            o = cfg["providers"]["ollama"]
            for modele, cle, attendu in [("qwen3:8b", "x", 403), ("cloud", o["apiKey"], 400),
                                         ("qwen3:8b", o["apiKey"], 409), ("qwen3:8b", o["apiKey"], 400)]:
                c = http.client.HTTPConnection("127.0.0.1", urlsplit(o["baseUrl"]).port, timeout=3)
                c.request("POST", "/v1/chat/completions", json.dumps({"model": modele}),
                          {"Authorization": "Bearer "+cle})
                r = c.getresponse()
                r.read()
                c.close()
                self.assertEqual(r.status, attendu)
        self.assertEqual(appels, [1])
