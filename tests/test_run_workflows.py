"""Passerelle workflows : cellule_cli.py et le script .workflows/scripts/controle-factures.js.

Le script est exécuté par tests/simuler_workflow.mjs (Node) : sh lance vraiment cellule_cli.py,
agent et input sont simulés. Le vrai run, durable dans le host harness, se teste sur un poste avec
workflows installé (voir le README).
"""

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
SCRIPT = ".workflows/scripts/controle-factures.js"
REPONSES = ["blabla", "demander le justificatif", "accepter réception partielle confirmée", "demander les deux enregistrements", "reçues"]


def cli(*mots, db, cwd=RACINE):
    sortie = subprocess.run([sys.executable, "cellule_cli.py", *mots], cwd=cwd, capture_output=True, text=True,
                            env={**os.environ, "CELLULE_DB": str(db)}, check=True)
    return json.loads(sortie.stdout)


class LigneDeCommande(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="cellule-cli-"))
        self.db = self.tmp / "demo.sqlite"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_parcours(self):
        self.assertTrue(cli("charger", db=self.db)["ok"])
        c = cli("controler", db=self.db)
        self.assertEqual((c["compteurs"]["sans_ecart"], c["compteurs"]["a_examiner_ou_completer"]), (2, 4))
        self.assertEqual(c["compteurs"]["total"], "10 850,00 € HT")
        self.assertEqual([d["case_id"] for d in c["dossiers"] if d["a_examiner"]], ["DOS-F002", "DOS-F003", "DOS-F004"])
        prompt = cli("prompt", "DOS-F002", db=self.db)["prompt"]
        for interdit in ("evaluation", "expected_status", "resultats-attendus", "passation"):
            self.assertNotIn(interdit, prompt)
        self.assertIn("N’utilise aucun outil", prompt)
        self.assertFalse(cli("decision", "DOS-F002", "peut-être", "Laure", db=self.db)["ok"])
        self.assertFalse(cli("decision", "DOS-F002", "accepter", "Laure", db=self.db)["ok"])  # raison obligatoire
        self.assertFalse(cli("decision", "DOS-F002", "valider", "Laure", db=self.db)["ok"])  # il y a un écart
        d = cli("decision", "DOS-F002", "demander le justificatif", "Laure", db=self.db)
        self.assertEqual(d["action"], "DEMANDER_PIECE")
        self.assertIn("22,00", d["brouillon"])
        r = cli("completer", "DOS-F005", "Laure", db=self.db)
        self.assertEqual((r["version"], r["libelle"]), (2, "sans écart détecté"))
        self.assertEqual(cli("bilan", db=self.db)["compteurs"]["sans_ecart"], 3)

    def test_note_agent_validee_ou_rejetee(self):
        cli("charger", db=self.db)
        cli("controler", db=self.db)
        bonne = {"invoice_document_id": "F002", "explanation": "Le prix facturé dépasse le prix commandé : écart de 200,00 € HT.",
                 "proposed_next_action": "Demander le justificatif du prix aux Achats.", "evidence_refs": ["F002_PRICE", "PO002_PRICE"],
                 "limitations": []}
        self.assertEqual(cli("note-ia", "DOS-F002", json.dumps(bonne), db=self.db)["status"], "OK")
        fausse = {**bonne, "explanation": "Le prix facturé dépasse le prix commandé : écart de 250,00 € HT."}
        r = cli("note-ia", "DOS-F002", json.dumps(fausse), db=self.db)
        self.assertEqual(r["status"], "REJETEE")
        self.assertEqual(cli("note-ia", "DOS-F002", json.dumps({"error": "délai"}), db=self.db)["status"], "ERREUR")
        with sqlite3.connect(self.db) as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM notes WHERE status = 'EN_COURS'").fetchone()[0], 0)
            statut = con.execute("SELECT proposed_status FROM analyses WHERE case_id = 'DOS-F002'").fetchone()[0]
        self.assertEqual(statut, "ECART_A_EXAMINER")  # une note ne change jamais le statut

    def test_juge(self):
        cli("charger", db=self.db)
        cli("controler", db=self.db)
        note = {"invoice_document_id": "F002", "explanation": "Le prix facturé dépasse le prix commandé : écart de 200,00 € HT.",
                "proposed_next_action": "Demander le justificatif du prix aux Achats.", "evidence_refs": ["F002_PRICE", "PO002_PRICE"],
                "limitations": []}
        ok = cli("note-ia", "DOS-F002", json.dumps(note), db=self.db)
        prompt = cli("prompt-juge", "DOS-F002", str(ok["note_pk"]), db=self.db)["prompt"]
        self.assertIn("Note à juger", prompt)
        self.assertIn("Prudence", prompt)
        for interdit in ("evaluation", "expected_status", "resultats-attendus"):
            self.assertNotIn(interdit, prompt)

        def avis(non=()):
            return json.dumps({c: {"reponse": "non" if c in non else "oui", "raison": f"raison {c}"}
                               for c in ("preuves", "clarte", "action", "prudence", "concision")})

        j = cli("jugement", str(ok["note_pk"]), avis(["concision"]), db=self.db)
        self.assertEqual((j["score"], j["passe"], j["score_texte"]), (0.8, True, "4/5"))
        j = cli("jugement", str(ok["note_pk"]), avis(["clarte", "action"]), "--tour", "2", db=self.db)
        self.assertEqual((j["score"], j["passe"]), (0.6, False))
        self.assertEqual(j["remarques"], ["Clarté : raison clarte", "Action : raison action"])
        self.assertFalse(cli("jugement", str(ok["note_pk"]), '{"preuves": {"reponse": "peut-être"}}', db=self.db)["ok"])
        self.assertFalse(cli("jugement", str(ok["note_pk"]), '{"error": "délai"}', db=self.db)["ok"])
        rejet = cli("note-ia", "DOS-F002", json.dumps({**note, "explanation": "Écart de 250,00 € HT."}), db=self.db)
        self.assertFalse(cli("jugement", str(rejet["note_pk"]), avis(), db=self.db)["ok"])  # une note rejetée ne se juge pas
        sys.path.insert(0, str(RACINE))
        from cellule.workflow import Cellule
        c = Cellule(self.db, RACINE / "donnees")
        try:
            notes = c.dossier("DOS-F002")["notes"]
        finally:
            c.close()
        self.assertEqual([j["score"] for j in notes[0]["jugements"]], [0.8, 0.6])
        self.assertEqual(notes[1]["jugements"], [])

    def test_copie_demo_sans_resultats_attendus(self):
        cible = self.tmp / "copie"
        r = cli("copie-demo", str(cible), db=self.db)
        self.assertTrue(r["ok"])
        self.assertFalse((cible / "evaluation").exists())
        self.assertFalse((cible / "tests").exists())
        self.assertTrue((cible / SCRIPT).exists())
        self.assertFalse(cli("copie-demo", str(cible), db=self.db)["ok"])  # dossier déjà rempli


@unittest.skipUnless(shutil.which("node"), "Node.js absent")
class ScriptDuRun(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="cellule-run-"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def lancer(self, cwd, db, args=None, agent="valide", reponses=REPONSES, juge="content"):
        env = {**os.environ, "CELLULE_DB": str(db), "ARGS": json.dumps(args or {}), "AGENT": agent, "JUGE": juge,
               "REPONSES": json.dumps(reponses)}
        p = subprocess.run(["node", str(RACINE / "tests" / "simuler_workflow.mjs"), SCRIPT], cwd=cwd, env=env,
                           capture_output=True, text=True, check=True)
        return json.loads(p.stdout.strip().splitlines()[-1])

    def test_run_sans_ia(self):
        r = self.lancer(RACINE, self.tmp / "a.sqlite")
        self.assertNotIn("erreur", r, r)
        rapport = r["resultat"]["report"]
        self.assertEqual(rapport[:2], ["6 dossiers · 10 850,00 € HT", "3 sans écart · 3 à examiner ou compléter"])
        self.assertIn("DOS-F002 · Demander une pièce ou une correction", rapport)
        self.assertIn("DOS-F005 · repris en v2 · sans écart détecté", rapport)
        self.assertEqual(r["appels"], {"analyse": 0, "juge": 0, "input": 5})  # une réponse mal tapée : la question est reposée

    def test_ia_refusee_a_cote_des_resultats_attendus(self):
        r = self.lancer(RACINE, self.tmp / "b.sqlite", args={"ia": True})
        self.assertIn("evaluation/", r["erreur"])
        self.assertEqual(r["appels"]["analyse"], 0)

    def test_ia_dans_une_copie(self):
        copie = self.tmp / "copie"
        cli("copie-demo", str(copie), db=self.tmp / "x.sqlite")
        cas = (
            # agent, juge, statuts des notes, appels analyse, appels juge, jugements (tour, passe)
            ("valide", "content", {"OK"}, 3, 3, [(1, 1)] * 3),
            ("valide", "exigeant", {"OK"}, 6, 6, [(1, 0), (2, 1)] * 3),
            ("faux", "content", {"REJETEE"}, 6, 0, []),
        )
        for agent, juge, statuts_attendus, n_analyse, n_juge, jugements_attendus in cas:
            db = self.tmp / f"{agent}-{juge}.sqlite"
            r = self.lancer(copie, db, args={"ia": True}, agent=agent, juge=juge)
            self.assertNotIn("erreur", r, r)
            self.assertEqual((r["appels"]["analyse"], r["appels"]["juge"]), (n_analyse, n_juge), (agent, juge))
            with sqlite3.connect(db) as con:
                statuts = {s for (s,) in con.execute("SELECT status FROM notes WHERE mode = 'PI'")}
                jugements = con.execute("SELECT tour, passe FROM jugements ORDER BY case_id, jugement_pk").fetchall()
                f002 = con.execute("SELECT proposed_status FROM analyses WHERE case_id = 'DOS-F002'").fetchone()[0]
            self.assertEqual(statuts, statuts_attendus)
            self.assertEqual(jugements, jugements_attendus, (agent, juge))
            self.assertEqual(f002, "ECART_A_EXAMINER")  # ni la note ni le juge ne changent le statut
            if juge == "exigeant":
                self.assertIn("DOS-F002 · tour 2 · juge 5/5 · note retenue", r["resultat"]["report"])

    def test_f005_reste_a_completer_sans_pieces(self):
        r = self.lancer(RACINE, self.tmp / "c.sqlite", reponses=REPONSES[1:4] + ["pas encore"])
        self.assertIn("DOS-F005 · reste à compléter", r["resultat"]["report"])
        self.assertIn("2 sans écart · 4 à examiner ou compléter", r["resultat"]["report"])


if __name__ == "__main__":
    unittest.main()
