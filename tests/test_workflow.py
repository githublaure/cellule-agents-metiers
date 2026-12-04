"""Orchestrateur + SQLite : historique, revue humaine, reprise F005, réimport, redémarrage, export."""

import copy
import json
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))

from cellule import rules  # noqa: E402
from cellule.money import to_minor  # noqa: E402
from cellule.workflow import ActionRefusee, Cellule  # noqa: E402

ORACLE_REPRISE = json.loads((RACINE / "evaluation/resultats-attendus-reprise-f005.json").read_text(encoding="utf-8"))


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="cellule-test-"))
        self.data = self.dir / "donnees"
        shutil.copytree(RACINE / "donnees", self.data)
        self.db = self.dir / "demo.sqlite"
        self.c = Cellule(self.db, self.data)

    def tearDown(self):
        self.c.close()
        shutil.rmtree(self.dir, ignore_errors=True)

    def n(self, table):
        return self.c.db.un(f"SELECT COUNT(*) AS n FROM {table}")["n"]

    def lot_controle(self):
        self.c.charger_jeu()
        return self.c.lancer_controles()


class LotInitial(Base):
    def test_chargement_puis_controles(self):
        bilan = self.c.charger_jeu()
        self.assertEqual(len(bilan["dossiers_crees"]), 6)
        self.assertEqual(self.c.compteurs()["a_traiter"], 6)
        r = self.c.lancer_controles()
        c = r["compteurs"]
        self.assertEqual((c["dossiers"], c["total_ht_minor"], c["sans_ecart"], c["a_examiner_ou_completer"]), (6, 1085000, 2, 4))
        statuts = {d["invoice_document_id"]: (d["proposed_status"], d["review_status"]) for d in self.c.dossiers()}
        self.assertEqual(statuts["F005"], (rules.A_COMPLETER, "EN_ATTENTE_COMPLEMENT"))
        self.assertEqual(statuts["F002"], (rules.ECART, "A_REVOIR"))

    def test_relancer_ne_duplique_pas(self):
        self.lot_controle()
        self.assertEqual(self.c.lancer_controles()["analyses"], [])
        self.assertEqual(self.n("analyses"), 6)

    def test_cartes_alimentees_par_des_evenements_reels(self):
        self.lot_controle()
        cartes = {f["id"]: f for f in self.c.etat_fonctions()}
        for fid in ("orchestrateur", "lecture", "referentiel", "rapprochement", "coherence", "analyse", "validation", "tracabilite"):
            self.assertIsNotNone(cartes[fid]["dernier"], fid)
            self.assertGreater(cartes[fid]["nb"], 0)
        # chaque étape métier a un événement par dossier
        for fid in ("lecture", "referentiel", "rapprochement", "coherence", "analyse"):
            self.assertEqual(cartes[fid]["nb"], 6)


class RevueHumaine(Base):
    def test_demande_de_justificatif_horodatee(self):
        self.lot_controle()
        d = self.c.enregistrer_decision("DOS-F002", "DEMANDER_PIECE", "Laure", "Justificatif demandé")
        self.assertEqual(d["review_status"], "EN_ATTENTE_COMPLEMENT")
        self.assertIn("aucun", self.c.journal("DOS-F002")[0]["detail"])  # brouillon, aucun message envoyé
        self.assertIn("24,00 €", d["draft_request"])
        rev = self.c.dossier("DOS-F002")["reviews"][0]
        self.assertEqual((rev["author"], rev["analysis_id"]), ("Laure", "DOS-F002-A1"))
        self.assertTrue(rev["created_at"].endswith("Z"))
        # le résultat calculé n'est pas modifié par la revue
        self.assertEqual(self.c.dossier("DOS-F002")["analyses"][0]["proposed_status"], rules.ECART)

    def test_regles_des_decisions(self):
        self.lot_controle()
        with self.assertRaises(ActionRefusee):
            self.c.enregistrer_decision("DOS-F002", "ACCEPTER_ECART", "Laure", "")
        with self.assertRaises(ActionRefusee):
            self.c.enregistrer_decision("DOS-F002", "REVUE_SANS_ECART", "Laure", "")
        with self.assertRaises(ActionRefusee):
            self.c.enregistrer_decision("DOS-F001", "ACCEPTER_ECART", "Laure", "ok")
        with self.assertRaises(ActionRefusee):
            self.c.enregistrer_decision("DOS-F001", "REVUE_SANS_ECART", "", "")
        ok = self.c.enregistrer_decision("DOS-F002", "ACCEPTER_ECART", "Laure", "Avenant reçu")
        self.assertEqual(ok["review_status"], "REVUE_ENREGISTREE")

    def test_meme_decision_pas_enregistree_deux_fois(self):
        self.lot_controle()
        self.c.enregistrer_decision("DOS-F001", "REVUE_SANS_ECART", "Laure", "")
        again = self.c.enregistrer_decision("DOS-F001", "REVUE_SANS_ECART", "Laure", "")
        self.assertTrue(again["deja_enregistree"])
        self.assertEqual(self.n("reviews"), 1)


class RepriseF005(Base):
    def test_parcours_complet_conforme_a_l_oracle(self):
        self.lot_controle()
        self.c.enregistrer_decision("DOS-F002", "DEMANDER_PIECE", "Laure", "")
        avant = {d["case_id"]: d["version"] for d in self.c.dossiers()}

        # Complément seul : rien n'est validé
        self.c.ajouter_complement()
        self.assertFalse(self.c.reprise_disponible("DOS-F005"))
        self.assertEqual(self.c.lancer_controles()["analyses"], [])
        with self.assertRaises(ActionRefusee):
            self.c.confirmer_association("association_f005", "")

        self.c.confirmer_association("association_f005", "Laure")
        with self.assertRaises(ActionRefusee):
            self.c.confirmer_association("association_f005", "Laure")
        self.assertTrue(self.c.reprise_disponible("DOS-F005"))
        r = self.c.reprendre_dossier("DOS-F005")
        self.assertEqual(r["nouvelle_analyse"]["version"], 2)

        # SOURCE_PRESERVED : la facture source reste inchangée
        self.assertIsNone(self.c.dossier("DOS-F005")["facture"]["purchase_order_ref"])
        # VERSION_PRESERVED
        versions = {a["version"]: a for a in self.c.dossier("DOS-F005")["analyses"]}
        self.assertEqual(versions[1]["proposed_status"], rules.A_COMPLETER)
        self.assertEqual(versions[1]["result"]["anomalies"][0]["code"], rules.COMMANDE_NON_RETROUVEE)
        # NO_UNNECESSARY_BATCH_RERUN
        apres = {d["case_id"]: d["version"] for d in self.c.dossiers()}
        self.assertEqual({k: v for k, v in apres.items() if k != "DOS-F005"}, {k: v for k, v in avant.items() if k != "DOS-F005"})
        # Oracle après reprise
        s = ORACLE_REPRISE["summary"]
        c = self.c.compteurs()
        self.assertEqual((c["dossiers"], c["total_ht_minor"], c["sans_ecart"], c["a_examiner_ou_completer"]),
                         (s["invoice_count"], to_minor(s["total_invoice_amount_ht"]), s["no_difference_detected_count"], s["review_or_complete_count"]))
        courant = {d["invoice_document_id"]: d for d in self.c.dossiers()}
        for attendu in ORACLE_REPRISE["invoice_results"]:
            fid = attendu["invoice_document_id"]
            with self.subTest(fid=fid):
                self.assertEqual(courant[fid]["proposed_status"], attendu["expected_status"])
                self.assertEqual(courant[fid]["anomalies"], attendu["expected_anomaly_codes"])
                self.assertEqual(courant[fid]["next_action"], attendu["next_action"])
        f5 = self.c.dossier("DOS-F005")["analyses"][0]
        self.assertEqual(f5["version"], attendu_f5 := 2)
        self.assertEqual(f5["review_status"], "A_REVOIR")
        self.assertTrue({"F005", "PO-005", "REC-005", "association_f005"} <= {p["source_id"] for p in f5["result"]["evidence"]})
        self.assertEqual(attendu_f5, next(x for x in ORACLE_REPRISE["invoice_results"] if x["invoice_document_id"] == "F005")["expected_current_analysis_version"])
        # La décision F002 reste rattachée à sa version
        self.assertEqual(self.c.dossier("DOS-F002")["reviews"][0]["analysis_id"], "DOS-F002-A1")

    def test_reprise_sans_nouveaute(self):
        self.lot_controle()
        r = self.c.reprendre_dossier("DOS-F001")
        self.assertIsNone(r["nouvelle_analyse"])


class ReimportEtPersistance(Base):
    def test_base_d_avant_la_colonne_source(self):
        # une base créée par une version précédente : events sans colonne source
        self.c.close()
        ancienne = self.dir / "ancienne.sqlite"
        cx = sqlite3.connect(ancienne)
        cx.execute("CREATE TABLE events (event_pk INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, case_id TEXT, analysis_id TEXT,"
                   " analysis_version INTEGER, function_id TEXT NOT NULL, actor TEXT NOT NULL, action TEXT NOT NULL, status TEXT NOT NULL,"
                   " detail TEXT, refs_json TEXT NOT NULL, mode TEXT NOT NULL, duration_ms REAL)")
        cx.execute("INSERT INTO events(at, function_id, actor, action, status, refs_json, mode) VALUES ('t', 'orchestrateur', 'code', 'Lot reçu', 'OK', '[]', 'DETERMINISTE')")
        cx.commit(); cx.close()
        self.c = Cellule(ancienne, self.data, "workflows charger")
        self.c.charger_jeu()
        evts = self.c.evenements_depuis(0)
        self.assertEqual(evts[0]["source"], "")                                  # origine inconnue, pas inventée
        self.assertEqual({e["source"] for e in evts[1:]}, {"workflows charger"})
        self.c.close()
        self.c = Cellule(ancienne, self.data)                                    # rouvrir ne refait pas la migration
        self.assertEqual(self.c.evenements_depuis(0)[0]["source"], "")

    def test_reimport_f001_sans_doublon(self):
        self.lot_controle()
        self.c.enregistrer_decision("DOS-F001", "REVUE_SANS_ECART", "Laure", "")
        avant = (self.n("cases"), self.n("analyses"), self.n("reviews"), self.n("sources"))
        bilan = self.c.reimporter("F001")
        self.assertEqual(bilan["reimports"], ["F001"])
        self.assertEqual(bilan["dossiers_crees"], [])
        self.c.lancer_controles()
        self.assertEqual((self.n("cases"), self.n("analyses"), self.n("reviews"), self.n("sources")), avant)
        self.assertTrue(any(e["action"] == "Réimport rattaché" for e in self.c.journal("DOS-F001")))

    def test_rechargement_complet_du_lot_idempotent(self):
        self.lot_controle()
        avant = (self.n("cases"), self.n("analyses"), self.n("sources"))
        self.c.charger_jeu()
        self.c.lancer_controles()
        self.assertEqual((self.n("cases"), self.n("analyses"), self.n("sources")), avant)

    def test_document_different_meme_cle_conserve_et_signale(self):
        self.lot_controle()
        jeu = json.loads((self.data / "entrees.json").read_text(encoding="utf-8"))
        f1 = next(f for f in jeu["invoices"] if f["document_id"] == "F001")
        f1["invoice_number"] = "INV 001"
        f1["due_date"] = "2026-12-31"
        (self.data / "variante.json").write_text(json.dumps(dict(jeu, invoices=[f1])), encoding="utf-8")
        bilan = self.c.charger_jeu("variante.json", seulement={"F001"}, kind="reimport")
        self.assertEqual(bilan["dossiers_crees"], ["DOS-F001-2"])
        self.c.lancer_controles()
        statuts = {d["case_id"]: d["proposed_status"] for d in self.c.dossiers()}
        self.assertEqual(statuts["DOS-F001-2"], rules.DOUBLON)
        self.assertEqual(statuts["DOS-F001"], rules.DOUBLON)   # le candidat est signalé des deux côtés
        self.assertEqual(len(self.c.db.tous("SELECT 1 FROM sources WHERE document_id = 'F001'")), 2)

    def test_redemarrage_conserve_tout(self):
        self.lot_controle()
        self.c.enregistrer_decision("DOS-F002", "DEMANDER_PIECE", "Laure", "")
        self.c.ajouter_complement()
        self.c.confirmer_association("association_f005", "Laure")
        self.c.reprendre_dossier("DOS-F005")
        def instantane():
            dossiers = self.c.export_lot()["dossiers"]
            for d in dossiers:
                d.pop("genere_le")
            return json.dumps(dossiers, sort_keys=True)
        etat_avant = instantane()
        self.c.close()
        self.c = Cellule(self.db, self.data)
        self.assertEqual(instantane(), etat_avant)
        self.assertEqual(self.c.compteurs()["sans_ecart"], 3)

    def test_export_relisible(self):
        self.lot_controle()
        self.c.expliquer_par_regles("DOS-F002")
        lot = json.loads(json.dumps(self.c.export_lot(), ensure_ascii=False))
        self.assertEqual(lot["compteurs"]["dossiers"], 6)
        d2 = next(d for d in lot["dossiers"] if d["case"]["case_id"] == "DOS-F002")
        meta = d2["analyses"][0]["result"]["analysis_metadata"]
        self.assertEqual((meta["analysis_version"], meta["control_mode"]), (1, "DETERMINISTIC_RULES"))
        self.assertEqual(d2["notes"][0]["mode"], "REGLES")
        self.assertTrue(all("mode" in e for e in d2["events"]))

    def test_remise_a_zero(self):
        self.lot_controle()
        self.c.reinitialiser()
        self.assertEqual(self.n("cases"), 0)
        self.assertEqual(self.c.compteurs()["dossiers"], 0)

    def test_donnee_invalide_bloque_le_dossier(self):
        jeu = json.loads((self.data / "entrees.json").read_text(encoding="utf-8"))
        jeu = copy.deepcopy(jeu)
        jeu["invoices"][0]["lines"][0]["unit_price_ht"] = None
        (self.data / "entrees.json").write_text(json.dumps(jeu), encoding="utf-8")
        self.lot_controle()
        d = {x["case_id"]: x for x in self.c.dossiers()}["DOS-F001"]
        self.assertEqual((d["execution_status"], d["proposed_status"]), ("BLOQUE", None))
        self.assertEqual(self.c.compteurs()["bloques"], 1)
        with self.assertRaises(ActionRefusee):
            self.c.enregistrer_decision("DOS-F001", "DEMANDER_PIECE", "Laure", "")


if __name__ == "__main__":
    unittest.main()
