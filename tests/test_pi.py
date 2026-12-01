"""Adaptateur Pi testé avec une fausse commande `pi` (aucun modèle réel n'est appelé)."""

import json
import os
import shutil
import stat
import sys
import tempfile
import unittest
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))

from cellule import rules  # noqa: E402
from cellule.adapters import pi_cli  # noqa: E402
from cellule.workflow import ActionRefusee, Cellule  # noqa: E402

JEU = json.loads((RACINE / "donnees/entrees.json").read_text(encoding="utf-8"))
ORACLE_TEXTE = (RACINE / "evaluation/resultats-attendus.json").read_text(encoding="utf-8")


@unittest.skipIf(os.name == "nt", "fausse commande pi écrite en script shell")
class AvecFauxPi(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="cellule-pi-test-"))
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        lanceur = bin_dir / "pi"
        lanceur.write_text(f"#!/bin/sh\nexec {sys.executable} {RACINE / 'tests/fake_pi.py'} \"$@\"\n")
        lanceur.chmod(lanceur.stat().st_mode | stat.S_IEXEC)
        self.env_avant = dict(os.environ)
        os.environ["PATH"] = f"{bin_dir}{os.pathsep}{os.environ['PATH']}"
        os.environ["FAKE_PI_LOG"] = str(self.tmp / "appels.jsonl")
        os.environ["FAKE_PI_COUNTER"] = str(self.tmp / "compteur")
        self.result = rules.controler(rules.contexte_depuis_jeu(JEU, "F002")).result
        self.facture = next(f for f in JEU["invoices"] if f["document_id"] == "F002")
        self.config = pi_cli.PiConfig(modele="fake-model-1", fournisseur="fake-provider", delai_s=20)

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.env_avant)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def scenario(self, nom):
        os.environ["FAKE_PI_SCENARIO"] = nom

    def appels(self):
        chemin = self.tmp / "appels.jsonl"
        return [json.loads(l) for l in chemin.read_text(encoding="utf-8").splitlines()] if chemin.exists() else []

    def expliquer(self, nom, **kw):
        self.scenario(nom)
        return pi_cli.expliquer(self.result, self.facture, kw.get("config", self.config))


class Detection(AvecFauxPi):
    def test_version_et_aide_lues(self):
        d = pi_cli.detecter("pi")
        self.assertTrue(d.disponible, d.erreur)
        self.assertEqual(d.version, "1.6.0-fake")
        self.assertEqual(d.manquantes, [])
        self.assertTrue(d.mode_json)

    def test_aide_sans_isolement_refusee(self):
        self.scenario("aide_sans_isolement")
        d = pi_cli.detecter("pi")
        self.assertFalse(d.disponible)
        self.assertIn("--no-tools", d.erreur)

    def test_binaire_absent(self):
        d = pi_cli.detecter("pi-introuvable-xyz")
        self.assertFalse(d.disponible)
        self.assertIn("introuvable", d.erreur)


class Appels(AvecFauxPi):
    def test_appel_reussi_isole(self):
        r = self.expliquer("ok")
        self.assertEqual(r["status"], "OK", r["errors"])
        self.assertEqual(r["meta"]["launches"], 1)
        self.assertEqual(r["meta"]["model"], "fake-model-1")
        self.assertEqual(r["meta"]["tokens"]["output"], 150)
        self.assertEqual(r["meta"]["cost"], 0.0042)
        appel = self.appels()[0]
        for option in ("--mode", "json", "--no-tools", "--no-session", "--no-extensions", "--no-skills",
                       "--no-prompt-templates", "--no-context-files", "--no-approve", "--model", "--provider"):
            self.assertIn(option, appel["argv"])
        # Répertoire de travail vide, hors du projet : rien à lire
        self.assertEqual(appel["cwd_listing"], [])
        self.assertNotIn(str(RACINE), appel["cwd"])
        # Le prompt ne contient ni l'oracle ni le document de passation
        prompt = appel["prompt"]
        for interdit in ("expected_status", "resultats-attendus", "Oracle", "passation", "evaluation", "expected_amounts_ht"):
            self.assertNotIn(interdit, prompt)
        self.assertNotIn(ORACLE_TEXTE[:200], prompt)
        self.assertIn("PRIX_UNITAIRE_SUPERIEUR_COMMANDE", prompt)   # résultat calculé, autorisé

    def test_extension_choisie_seule_chargee(self):
        r = self.expliquer("ok")
        self.assertNotIn("--extension", self.appels()[0]["argv"])
        self.config = pi_cli.PiConfig(modele="sonnet", fournisseur="claude-code-cli", delai_s=20,
                                      extension="npm:extension-claude-code")
        r = self.expliquer("ok")
        self.assertEqual(r["status"], "OK", r["errors"])
        argv = self.appels()[-1]["argv"]
        self.assertIn("--no-extensions", argv)          # les autres extensions restent coupées
        i = argv.index("--extension")
        self.assertEqual(argv[i + 1], "npm:extension-claude-code")
        self.assertEqual(argv[argv.index("--provider") + 1], "claude-code-cli")

    def test_extension_clonee_chemin_developpe(self):
        # pi install https://github.com/earendil-works/pi-claude-code clone sous ~/.pi/agent/git/…
        chemin = "~/.pi/agent/git/github.com/earendil-works/pi-claude-code"
        self.config = pi_cli.PiConfig(modele="claude-sonnet-5-5", fournisseur="claude-code", delai_s=20,
                                      extension=chemin)
        r = self.expliquer("ok")
        self.assertEqual(r["status"], "OK", r["errors"])
        argv = self.appels()[-1]["argv"]
        source = argv[argv.index("--extension") + 1]
        self.assertFalse(source.startswith("~"))
        self.assertTrue(source.endswith("/.pi/agent/git/github.com/earendil-works/pi-claude-code"))

    def test_bloc_de_code_accepte(self):
        self.assertEqual(self.expliquer("bloc_code")["status"], "OK")

    def test_relances_internes_relevees(self):
        r = self.expliquer("relances_internes")
        self.assertEqual(r["status"], "OK")
        self.assertEqual(r["meta"]["internal_retries"], 1)

    def test_mauvais_montant_rejete(self):
        avant = json.dumps(self.result, sort_keys=True)
        r = self.expliquer("mauvais_montant")
        self.assertEqual(r["status"], "REJETEE")
        self.assertTrue(any("montant" in e for e in r["errors"]))
        self.assertEqual(r["meta"]["launches"], 2)
        self.assertEqual(json.dumps(self.result, sort_keys=True), avant)  # résultat métier intact

    def test_reference_inconnue_rejetee(self):
        r = self.expliquer("reference_inconnue")
        self.assertEqual(r["status"], "REJETEE")
        self.assertTrue(any("PREUVE_INVENTEE" in e for e in r["errors"]))

    def test_autorisation_de_paiement_rejetee(self):
        self.assertEqual(self.expliquer("injection")["status"], "REJETEE")

    def test_json_invalide_deux_lancements_au_plus(self):
        r = self.expliquer("json_invalide")
        self.assertEqual(r["status"], "REJETEE")
        self.assertEqual(r["meta"]["launches"], 2)
        self.assertEqual(len(self.appels()), 2)

    def test_invalide_puis_valide(self):
        r = self.expliquer("invalide_puis_ok")
        self.assertEqual(r["status"], "OK")
        self.assertEqual(r["meta"]["launches"], 2)

    def test_erreur_fournisseur_sans_relance(self):
        r = self.expliquer("erreur_fournisseur")
        self.assertEqual(r["status"], "ERREUR")
        self.assertIn("429", r["errors"][-1])
        self.assertEqual(r["meta"]["launches"], 1)

    def test_aucun_message_final(self):
        r = self.expliquer("sans_message")
        self.assertEqual(r["status"], "ERREUR")
        self.assertIsNone(r["note"])

    def test_delai_depasse(self):
        cfg = pi_cli.PiConfig(modele="fake-model-1", delai_s=2)
        r = self.expliquer("lent", config=cfg)
        self.assertEqual(r["status"], "ERREUR")
        self.assertIn("Délai", r["errors"][-1])
        self.assertEqual(r["meta"]["launches"], 1)

    def test_sans_modele_aucun_lancement(self):
        r = self.expliquer("ok", config=pi_cli.PiConfig(modele=""))
        self.assertEqual(r["status"], "ERREUR")
        self.assertEqual(self.appels(), [])


class IntegrationWorkflow(AvecFauxPi):
    def setUp(self):
        super().setUp()
        self.data = self.tmp / "donnees"
        shutil.copytree(RACINE / "donnees", self.data)
        self.c = Cellule(self.tmp / "demo.sqlite", self.data)
        self.c.charger_jeu()
        self.c.lancer_controles()

    def tearDown(self):
        self.c.close()
        super().tearDown()

    def test_note_pi_stockee_a_part(self):
        self.scenario("ok")
        prep = self.c.preparer_note_pi("DOS-F002")
        self.assertTrue(self.c.etat()["pi_en_cours"])
        with self.assertRaises(ActionRefusee):
            self.c.preparer_note_pi("DOS-F003")          # une demande Pi à la fois
        issue = pi_cli.expliquer(prep["result"], prep["facture"], self.config)
        self.c.enregistrer_note_pi(prep["note_pk"], issue)
        d = self.c.dossier("DOS-F002")
        self.assertEqual([(n["mode"], n["status"]) for n in d["notes"]], [("PI", "OK")])
        self.assertEqual(d["analyses"][0]["proposed_status"], rules.ECART)       # résultat calculé inchangé
        self.assertEqual(len(d["analyses"]), 1)
        self.assertEqual(self.c.journal("DOS-F002")[0]["mode"], "PI")

    def test_note_rejetee_et_resultat_conserve(self):
        self.scenario("mauvais_montant")
        prep = self.c.preparer_note_pi("DOS-F002")
        self.c.enregistrer_note_pi(prep["note_pk"], pi_cli.expliquer(prep["result"], prep["facture"], self.config))
        d = self.c.dossier("DOS-F002")
        self.assertEqual(d["notes"][0]["status"], "REJETEE")
        self.assertEqual(d["analyses"][0]["proposed_status"], rules.ECART)

    def test_appel_orphelin_au_redemarrage(self):
        self.c.preparer_note_pi("DOS-F002")
        self.c.nettoyer_appels_pi_orphelins()
        self.assertFalse(self.c.etat()["pi_en_cours"])
        self.assertEqual(self.c.dossier("DOS-F002")["notes"][0]["status"], "ERREUR")


if __name__ == "__main__":
    unittest.main()
