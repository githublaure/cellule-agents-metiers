"""Version en ligne : une démo par visiteur, mode Pi désactivé, résultats attendus absents."""

import json
import shutil
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))

from cellule.server import Sessions, creer_serveur  # noqa: E402


class Visiteur:
    def __init__(self, base):
        self.base = base
        self.cookie = None

    def appel(self, chemin, corps=None):
        donnees = None if corps is None else json.dumps(corps).encode()
        req = urllib.request.Request(self.base + chemin, data=donnees, method="POST" if donnees is not None else "GET",
                                     headers={"Content-Type": "application/json"})
        if self.cookie:
            req.add_header("Cookie", self.cookie)
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                code, entetes, brut = r.status, r.headers, r.read()
        except urllib.error.HTTPError as e:
            code, entetes, brut = e.code, e.headers, e.read()
        pose = entetes.get("Set-Cookie")
        if pose:
            self.cookie = pose.split(";", 1)[0]
        return code, json.loads(brut) if brut.startswith(b"{") else brut

    def etat(self):
        return self.appel("/api/etat")[1]


class VersionEnLigne(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="cellule-public-"))
        self.sessions = Sessions(self.tmp / "sessions", RACINE / "donnees", secure=False)
        self.srv = creer_serveur(self.sessions, "127.0.0.1", 0)
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_une_demo_par_visiteur(self):
        a, b = Visiteur(self.base), Visiteur(self.base)
        self.assertEqual(a.appel("/")[0], 200)
        self.assertIsNotNone(a.cookie)
        self.assertEqual(a.appel("/api/charger-jeu", {})[0], 200)
        self.assertEqual(a.appel("/api/lancer-controles", {})[0], 200)
        compteurs_a = a.etat()["etat"]
        self.assertTrue(a.etat()["pi"]["public"])
        compteurs_b = b.etat()["etat"]
        self.assertNotEqual(a.cookie, b.cookie)
        self.assertNotEqual(json.dumps(compteurs_a, sort_keys=True), json.dumps(compteurs_b, sort_keys=True))
        # la remise à zéro de B ne touche pas la démo de A
        self.assertEqual(b.appel("/api/reinitialiser", {"confirmation": "REINITIALISER"})[0], 200)
        self.assertEqual(json.dumps(a.etat()["etat"], sort_keys=True), json.dumps(compteurs_a, sort_keys=True))

    def test_mode_pi_refuse(self):
        v = Visiteur(self.base)
        v.appel("/api/charger-jeu", {})
        v.appel("/api/lancer-controles", {})
        for chemin, corps in (("/api/mode", {"mode": "PI"}),
                              ("/api/pi/config", {"binaire": "/bin/sh", "modele": "x"}),
                              ("/api/pi/verifier", {})):
            code, data = v.appel(chemin, corps)
            self.assertEqual(code, 403, chemin)
            self.assertFalse(data["ok"])
        code, data = v.appel("/api/dossiers/DOS-F002/expliquer", {"mode": "PI"})
        self.assertEqual(code, 409)
        self.assertEqual(v.etat()["pi"]["mode"], "DETERMINISTE")
        code, _ = v.appel("/api/dossiers/DOS-F002/expliquer", {"mode": "REGLES"})
        self.assertEqual(code, 200)

    def test_cookie_invalide_et_menage(self):
        v = Visiteur(self.base)
        v.cookie = "cellule_sid=../../etc/passwd"
        v.appel("/api/etat")
        self.assertRegex(v.cookie, r"^cellule_sid=[0-9a-f]{32}$")
        self.sessions.duree = -1  # toute démo est expirée au prochain appel
        sid = v.cookie.split("=", 1)[1]
        self.assertTrue((self.tmp / "sessions" / f"{sid}.sqlite").exists())
        Visiteur(self.base).appel("/api/etat")
        self.assertFalse((self.tmp / "sessions" / f"{sid}.sqlite").exists())

    def test_image_sans_resultats_attendus(self):
        dockerfile = (RACINE / "Dockerfile").read_text()
        self.assertNotIn("evaluation", dockerfile.replace("# Les résultats attendus (evaluation/)", ""))
        self.assertIn("evaluation/", (RACINE / ".gcloudignore").read_text())


if __name__ == "__main__":
    unittest.main()
