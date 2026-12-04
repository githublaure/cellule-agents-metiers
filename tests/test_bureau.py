"""Onglet « Le bureau » : la logique de web/bureau.js passée sur un vrai journal.

Le journal vient d'un run --ia simulé (agent, juge exigeant, réponses humaines, reprise F005),
puis d'un réimport, d'une explication par règles et d'une revue sans écart. Le test Node
vérifie que chaque événement a un geste précis et que le tableau blanc finit comme l'app.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))

from cellule.workflow import Cellule  # noqa: E402

POSTIT = {"RAPPROCHE_SANS_ECART_DETECTE": "sans_ecart", "ECART_A_EXAMINER": "a_examiner",
          "DOUBLON_POTENTIEL_A_EXAMINER": "a_examiner", "A_COMPLETER": "a_completer", None: "bloque"}
REPONSES = ["demander le justificatif", "accepter réception partielle confirmée", "demander les deux enregistrements", "reçues"]


@unittest.skipUnless(shutil.which("node"), "Node.js absent")
class LogiqueDuBureau(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="cellule-bureau-"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def node(self, *args):
        return subprocess.run(["node", str(RACINE / "tests" / "test_bureau.mjs"), *args], capture_output=True, text=True)

    def test_exemples(self):
        p = self.node()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    def test_journal_complet(self):
        copie, db = self.tmp / "copie", self.tmp / "run.sqlite"
        subprocess.run([sys.executable, str(RACINE / "cellule_cli.py"), "--db", str(self.tmp / "x.sqlite"), "copie-demo", str(copie)],
                       check=True, capture_output=True)
        env = {**os.environ, "CELLULE_DB": str(db), "ARGS": json.dumps({"ia": True}), "AGENT": "valide", "JUGE": "exigeant",
               "REPONSES": json.dumps(REPONSES)}
        subprocess.run(["node", str(RACINE / "tests" / "simuler_workflow.mjs"), ".workflows/scripts/controle-factures.js"],
                       cwd=copie, env=env, check=True, capture_output=True)
        c = Cellule(db, copie / "donnees")
        try:
            c.reimporter("F001")
            c.expliquer_par_regles("DOS-F002")
            c.enregistrer_decision("DOS-F001", "REVUE_SANS_ECART", "Contrôleur")
            evenements = c.evenements_depuis(0)
            sources = {e["source"].split(" ")[0] for e in evenements}
            def revue(case_id):
                a = c._analyse_courante(case_id)
                r = c.db.un("SELECT action FROM reviews WHERE analysis_id = ? ORDER BY review_pk DESC LIMIT 1", a["analysis_id"])
                return False if not r else "piece" if r["action"] == "DEMANDER_PIECE" else True

            attendu = {
                "chaines": sum(e["action"] == "Contexte transmis" for e in evenements),
                "postits": {d["case_id"]: {"statut": POSTIT[d["proposed_status"]], "revue": revue(d["case_id"])} for d in c.dossiers()},
            }
        finally:
            c.close()
        self.assertEqual(attendu["chaines"], 7)                       # 6 dossiers + la reprise de F005
        self.assertEqual(sources, {"workflows", "app"})               # le run, puis les actions faites ici
        self.assertEqual(attendu["postits"]["DOS-F005"], {"statut": "sans_ecart", "revue": False})
        self.assertEqual(attendu["postits"]["DOS-F002"], {"statut": "a_examiner", "revue": "piece"})
        self.assertEqual(attendu["postits"]["DOS-F001"], {"statut": "sans_ecart", "revue": True})
        fichier = self.tmp / "journal.json"
        fichier.write_text(json.dumps({"evenements": evenements, "attendu": attendu}, ensure_ascii=False), encoding="utf-8")
        p = self.node(str(fichier))
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("ont un geste précis", p.stdout)


if __name__ == "__main__":
    unittest.main()
