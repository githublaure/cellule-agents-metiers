"""Moteur de règles seul : sans base, sans interface, sans IA. Comparé à l'oracle evaluation/."""

import copy
import json
import sys
import unittest
from decimal import Decimal
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))

from cellule import rules  # noqa: E402
from cellule.agents import expliquer_par_regles  # noqa: E402
from cellule.money import to_minor  # noqa: E402
from cellule.validation import valider_note, valider_resultat  # noqa: E402

JEU = json.loads((RACINE / "donnees/entrees.json").read_text(encoding="utf-8"))
ORACLE = json.loads((RACINE / "evaluation/resultats-attendus.json").read_text(encoding="utf-8"))
EXEMPLE_F002 = json.loads((RACINE / "evaluation/exemple-resultat-f002.json").read_text(encoding="utf-8"))
IDS = ["F001", "F002", "F003", "F004", "F005", "F006"]


def controle(fid, jeu=JEU, **kw):
    return rules.controler(rules.contexte_depuis_jeu(jeu, fid, **kw))


class OracleLotInitial(unittest.TestCase):
    def setUp(self):
        self.resultats = {fid: controle(fid) for fid in IDS}

    def test_chaque_dossier_conforme_a_l_oracle(self):
        for attendu in ORACLE["invoice_results"]:
            fid = attendu["invoice_document_id"]
            with self.subTest(fid=fid):
                c = self.resultats[fid]
                r = c.result
                self.assertFalse(c.bloque)
                self.assertEqual(r["proposed_status"], attendu["expected_status"])
                self.assertEqual([a["code"] for a in r["anomalies"]], attendu["expected_anomaly_codes"])
                attendus_minor = {k: to_minor(v) for k, v in attendu["expected_amounts_ht"].items()}
                self.assertEqual(r["calculated_amounts_ht_minor"], attendus_minor)
                self.assertTrue(set(attendu["required_evidence_document_ids"]) <= {p["source_id"] for p in r["evidence"]})
                self.assertIs(r["human_decision_required"], attendu["human_decision_required"])
                self.assertEqual(r["next_action"], attendu["next_action"])
                if "expected_unmatched_quantity" in attendu:
                    self.assertEqual(r["calculated_quantities"]["unmatched_quantity"], attendu["expected_unmatched_quantity"])

    def test_resultats_au_contrat_et_preuves_resolues(self):
        for fid, c in self.resultats.items():
            with self.subTest(fid=fid):
                self.assertEqual(valider_resultat(c.result, c.sources_utilisees), [])

    def test_synthese_du_lot(self):
        s = ORACLE["summary"]
        total = sum(to_minor(f["total_ht"]) for f in JEU["invoices"])
        self.assertEqual(total, to_minor(s["total_invoice_amount_ht"]))
        statuts = [c.result["proposed_status"] for c in self.resultats.values()]
        self.assertEqual(len(statuts), s["invoice_count"])
        self.assertEqual(statuts.count(rules.SANS_ECART), s["no_difference_detected_count"])
        self.assertEqual(len(statuts) - statuts.count(rules.SANS_ECART), s["review_or_complete_count"])
        m = {fid: c.result["calculated_amounts_ht_minor"] for fid, c in self.resultats.items()}
        self.assertEqual(m["F002"]["price_difference"], to_minor(s["price_difference_ht"]))
        self.assertEqual(m["F004"]["candidate_duplicate_amount"], to_minor(s["potential_duplicate_amount_ht"]))
        self.assertEqual(m["F003"]["unmatched_amount"], to_minor(s["unmatched_invoiced_amount_ht"]))

    def test_f002_comme_l_exemple(self):
        r = self.resultats["F002"].result
        checks = {c["check_id"]: c for c in r["checks"]}
        self.assertEqual(checks["PRIX_COMMANDE"]["status"], "FAIL")
        self.assertEqual(checks["RECEPTION"]["status"], "PASS")
        preuves = {p["evidence_id"]: p for p in r["evidence"]}
        for p in EXEMPLE_F002["evidence"]:
            self.assertEqual(preuves[p["evidence_id"]]["source_id"], p["source_id"])
            self.assertEqual(preuves[p["evidence_id"]]["field_path"], p["field_path"])
            self.assertEqual(preuves[p["evidence_id"]]["observed_value"], p["observed_value"])
        self.assertEqual(r["calculated_amounts_ht_minor"], EXEMPLE_F002["calculated_amounts_ht_minor"])
        # (24 − 22) × 100 = 200 € HT
        self.assertEqual((Decimal(24) - Decimal(22)) * 100 * 100, r["calculated_amounts_ht_minor"]["price_difference"])

    def test_f004_doublon_seulement_potentiel(self):
        r = self.resultats["F004"].result
        detail = r["anomalies"][0]["detail"]
        self.assertIn("potentiel", detail)
        self.assertIn("Aucune information de paiement", detail)
        self.assertNotIn("payé", detail.replace("paiement", ""))

    def test_f005_preuve_du_perimetre_de_recherche(self):
        r = self.resultats["F005"].result
        scope = [p for p in r["evidence"] if p["source_id"] == "search_scope"]
        self.assertEqual(scope[0]["observed_value"], JEU["search_scope"]["purchase_order_document_ids"])
        self.assertIn("ne prouve pas l’absence de commande", r["anomalies"][0]["detail"])


class ReglesParticulieres(unittest.TestCase):
    def test_normalisation_du_numero(self):
        self.assertEqual(rules.normaliser_numero("inv - 0012 a"), "INV0012A")
        self.assertEqual(rules.normaliser_numero("INV-001"), "INV001")

    def test_f005_reprise_avec_association_confirmee(self):
        complement = json.loads((RACINE / "donnees/complement-f005.json").read_text(encoding="utf-8"))
        assoc = dict(complement["proposed_association"], status="CONFIRMED", confirmed_by="Test", confirmed_at="2026-11-25T10:00:00Z")
        c = controle("F005", associations=[assoc], version=2, extra=complement)
        r = c.result
        self.assertEqual(r["proposed_status"], rules.SANS_ECART)
        self.assertEqual(r["next_action"], "Préparer la nouvelle analyse pour revue humaine.")
        self.assertTrue({"F005", "PO-005", "REC-005", "association_f005"} <= {p["source_id"] for p in r["evidence"]})
        self.assertEqual(valider_resultat(r, c.sources_utilisees), [])

    def test_association_seulement_proposee_ne_valide_rien(self):
        complement = json.loads((RACINE / "donnees/complement-f005.json").read_text(encoding="utf-8"))
        c = controle("F005", associations=[complement["proposed_association"]], extra=complement)
        self.assertEqual(c.result["proposed_status"], rules.A_COMPLETER)

    def test_plusieurs_anomalies_conservees(self):
        jeu = copy.deepcopy(JEU)
        f3 = next(f for f in jeu["invoices"] if f["document_id"] == "F003")
        f3["lines"][0]["unit_price_ht"] = 61
        f3["lines"][0]["line_amount_ht"] = 3050
        f3["total_ht"] = 3050
        r = controle("F003", jeu=jeu).result
        codes = [a["code"] for a in r["anomalies"]]
        self.assertIn(rules.PRIX_SUP, codes)
        self.assertIn(rules.QTE_SUP_RECEPTION, codes)
        self.assertIn("Demander le justificatif du prix", r["next_action"])
        self.assertIn("Vérifier la réception", r["next_action"])

    def test_donnee_invalide_bloque_sans_resultat_invente(self):
        jeu = copy.deepcopy(JEU)
        f1 = next(f for f in jeu["invoices"] if f["document_id"] == "F001")
        f1["lines"][0]["quantity"] = "dix"
        c = controle("F001", jeu=jeu)
        self.assertTrue(c.bloque)
        self.assertIsNone(c.result)
        self.assertIn("/lines/0/quantity", c.erreur)
        self.assertEqual(c.etapes[0].statut, "BLOQUE")

    def test_erreur_arithmetique_detectee(self):
        jeu = copy.deepcopy(JEU)
        f6 = next(f for f in jeu["invoices"] if f["document_id"] == "F006")
        f6["total_ht"] = 1600
        r = controle("F006", jeu=jeu).result
        self.assertIn(rules.ERREUR_TOTAL, [a["code"] for a in r["anomalies"]])

    def test_sortie_incomplete_refusee(self):
        c = controle("F002")
        sans_preuve = dict(c.result, evidence=[])
        self.assertTrue(valider_resultat(sans_preuve, c.sources_utilisees))
        preuve_fausse = copy.deepcopy(c.result)
        preuve_fausse["evidence"][0]["observed_value"] = 999
        self.assertTrue(any("≠ source" in e for e in valider_resultat(preuve_fausse, c.sources_utilisees)))
        ref_inconnue = copy.deepcopy(c.result)
        ref_inconnue["anomalies"][0]["evidence_refs"].append("INVENTEE")
        self.assertTrue(any("inexistante" in e for e in valider_resultat(ref_inconnue, c.sources_utilisees)))

    def test_empreinte_stable_et_sensible(self):
        a, b = controle("F001").input_hash, controle("F001").input_hash
        self.assertEqual(a, b)
        jeu = copy.deepcopy(JEU)
        next(r for r in jeu["goods_receipts"] if r["document_id"] == "REC-001")["receipt_date"] = "2026-11-18"
        self.assertNotEqual(a, controle("F001", jeu=jeu).input_hash)


class NotesParRegles(unittest.TestCase):
    def test_limites_hors_dossier(self):
        r = controle("F003").result
        n = expliquer_par_regles(r)
        n["limitations"] = ["20000 centimes = 200,00 €"]
        self.assertTrue(any("montant" in e for e in valider_note(n, r)))

    def test_notes_valides_pour_les_six(self):
        for fid in IDS:
            with self.subTest(fid=fid):
                r = controle(fid).result
                self.assertEqual(valider_note(expliquer_par_regles(r), r), [])

    def test_note_avec_mauvais_montant_rejetee(self):
        r = controle("F002").result
        note = expliquer_par_regles(r)
        note["explanation"] = "Écart de 250 € HT sur F002."
        self.assertTrue(any("montant" in e for e in valider_note(note, r)))

    def test_enumeration_pas_lue_comme_un_montant(self):
        # « F004, 1 800,00 € » : la virgule suivie d'une espace sépare deux éléments, elle n'est pas dans le nombre
        r = controle("F002").result
        note = expliquer_par_regles(r)
        self.assertEqual(valider_note(dict(note, explanation="Pour F002, 2 400,00 € HT facturés contre 2 200,00 € HT."), r), [])
        self.assertTrue(valider_note(dict(note, explanation="Pour F002, 2 500,00 € HT facturés."), r))
        r3 = controle("F003").result
        note3 = expliquer_par_regles(r3)
        self.assertEqual(valider_note(dict(note3, explanation="DOS-F003 10 unités et 600,00 € HT à justifier."), r3), [])

    def test_note_autre_devise_ou_paiement_rejetee(self):
        r = controle("F002").result
        note = expliquer_par_regles(r)
        self.assertTrue(valider_note(dict(note, explanation="Écart de 200 USD constaté sur la facture."), r))
        self.assertTrue(valider_note(dict(note, proposed_next_action="La facture peut être payée."), r))


if __name__ == "__main__":
    unittest.main()
