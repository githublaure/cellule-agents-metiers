"""Serveur HTTP local : le parcours de démonstration de bout en bout par l'API (sans navigateur)."""

import json
import os
import shutil
import stat
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))

from cellule.server import Application, creer_serveur  # noqa: E402


class ParcoursHTTP(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="cellule-http-"))
        shutil.copytree(RACINE / "donnees", self.tmp / "donnees")
        self.app = Application(self.tmp / "demo.sqlite", self.tmp / "donnees")
        self.srv = creer_serveur(self.app, "127.0.0.1", 0)
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def get(self, chemin):
        with urllib.request.urlopen(self.base + chemin, timeout=10) as r:
            return r.status, r.headers, r.read()

    def post(self, chemin, corps=None, attendu=200):
        req = urllib.request.Request(self.base + chemin, data=json.dumps(corps or {}).encode(), method="POST",
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                code, data = r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            code, data = e.code, json.loads(e.read())
        self.assertEqual(code, attendu, data)
        return data

    def etat(self):
        return json.loads(self.get("/api/etat")[2])

    def test_page_et_fichiers(self):
        for chemin in ("/", "/app.css", "/app.js"):
            code, _, corps = self.get(chemin)
            self.assertEqual(code, 200)
            self.assertTrue(corps)
        with self.assertRaises(urllib.error.HTTPError):
            self.get("/../cellule/rules.py")

    def test_parcours_cinq_minutes(self):
        self.post("/api/lancer-controles", attendu=409)          # rien à contrôler avant le chargement
        self.post("/api/charger-jeu")
        c = self.post("/api/lancer-controles")["bilan"]["compteurs"]
        self.assertEqual((c["dossiers"], c["total_ht_minor"], c["sans_ecart"], c["a_examiner_ou_completer"]), (6, 1085000, 2, 4))

        note = self.post("/api/dossiers/DOS-F002/expliquer", {"mode": "REGLES"})["note"]
        self.assertEqual(note["status"], "OK")
        self.post("/api/dossiers/DOS-F002/decision", {"action": "ACCEPTER_ECART", "auteur": "Laure"}, attendu=409)
        d = self.post("/api/dossiers/DOS-F002/decision", {"action": "DEMANDER_PIECE", "auteur": "Laure", "commentaire": "Justificatif"})
        self.assertEqual(d["decision"]["review_status"], "EN_ATTENTE_COMPLEMENT")

        self.post("/api/complement-f005")
        self.post("/api/associations/association_f005/confirmer", {"auteur": ""}, attendu=409)
        self.post("/api/associations/association_f005/confirmer", {"auteur": "Laure"})
        r = self.post("/api/dossiers/DOS-F005/reprendre")
        self.assertEqual(r["nouvelle_analyse"]["version"], 2)

        b = self.post("/api/reimporter", {"document_id": "F001"})["bilan"]
        self.assertEqual((b["reimports"], b["dossiers_crees"]), (["F001"], []))
        c = self.etat()["etat"]["compteurs"]
        self.assertEqual((c["dossiers"], c["total_ht_minor"], c["sans_ecart"], c["a_examiner_ou_completer"]), (6, 1085000, 3, 3))

        code, entetes, corps = self.get("/api/export/lot")
        self.assertIn("attachment", entetes["Content-Disposition"])
        lot = json.loads(corps)
        self.assertEqual(lot["compteurs"]["sans_ecart"], 3)
        code, _, corps = self.get("/api/export/dossier/DOS-F005")
        self.assertEqual([a["version"] for a in json.loads(corps)["analyses"]], [2, 1])

        self.post("/api/reinitialiser", {}, attendu=400)          # confirmation obligatoire
        self.post("/api/reinitialiser", {"confirmation": "REINITIALISER"})
        self.assertEqual(self.etat()["etat"]["compteurs"]["dossiers"], 0)

    @unittest.skipIf(os.name == "nt", "fausse commande pi écrite en script shell")
    def test_mode_pi_avec_fausse_commande(self):
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        pi = bin_dir / "pi"
        pi.write_text(f"#!/bin/sh\nexec {sys.executable} {RACINE / 'tests/fake_pi.py'} \"$@\"\n")
        pi.chmod(pi.stat().st_mode | stat.S_IEXEC)
        os.environ["FAKE_PI_SCENARIO"] = "ok"
        try:
            self.post("/api/charger-jeu")
            self.post("/api/lancer-controles")
            self.post("/api/mode", {"mode": "PI"})
            self.post("/api/dossiers/DOS-F002/expliquer", {"mode": "PI"}, attendu=409)   # modèle non configuré
            self.post("/api/pi/config", {"binaire": str(pi), "modele": "fake-model-1"})
            det = self.post("/api/pi/verifier")["detection"]
            self.assertTrue(det["disponible"], det)
            self.post("/api/dossiers/DOS-F002/expliquer", {"mode": "PI"})
            for _ in range(100):
                if not self.etat()["pi"]["en_cours"]:
                    break
                time.sleep(0.1)
            pi_etat = self.etat()["pi"]
            self.assertEqual(pi_etat["dernier_appel"]["status"], "OK")
            self.assertEqual(pi_etat["mode"], "PI")
            dossier = json.loads(self.get("/api/dossiers/DOS-F002")[2])["dossier"]
            self.assertEqual(dossier["notes"][-1]["mode"], "PI")
            self.assertEqual(dossier["analyses"][0]["proposed_status"], "ECART_A_EXAMINER")
        finally:
            os.environ.pop("FAKE_PI_SCENARIO", None)


if __name__ == "__main__":
    unittest.main()
