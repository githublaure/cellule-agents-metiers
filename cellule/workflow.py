"""Orchestrateur de processus : import, contrôles, revue humaine, reprise, réimport, export.

Toutes les actions de l'interface passent par la classe `Cellule`. Chaque action est
une transaction SQLite et laisse des événements horodatés qui alimentent les cartes
des fonctions, le journal et l'export. Aucun appel Pi n'est déclenché ici sans
demande explicite (voir `preparer_note_pi` / `enregistrer_note_pi`).
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from . import rules
from .agents import FONCTIONS, GRILLE_JUGE, MENTION_REGLES, NOMS_FONCTIONS, ORCHESTRATEUR, SEUIL_JUGE, expliquer_par_regles
from .money import format_eur, to_minor
from .storage import Store, dumps, loads, maintenant
from .validation import valider_note, valider_resultat

REVUE_A_REVOIR = "A_REVOIR"
REVUE_COMPLEMENT = "EN_ATTENTE_COMPLEMENT"
REVUE_ENREGISTREE = "REVUE_ENREGISTREE"

DECISIONS = {
    "DEMANDER_PIECE": "Demander une pièce ou une correction",
    "ACCEPTER_ECART": "Accepter l’écart avec justification",
    "REVUE_SANS_ECART": "Enregistrer une revue sans écart",
}

LIBELLES_EXECUTION = {"A_TRAITER": "À traiter", "EN_COURS": "En cours", "TERMINE": "Terminé", "BLOQUE": "Bloqué"}
LIBELLES_REVUE = {REVUE_A_REVOIR: "À revoir", REVUE_COMPLEMENT: "En attente de complément", REVUE_ENREGISTREE: "Revue enregistrée"}

FICHIER_LOT = "entrees.json"
FICHIER_COMPLEMENT = "complement-f005.json"


class ActionRefusee(Exception):
    """Action impossible dans l'état actuel (message affichable tel quel)."""


def _hash_fichier(texte: str) -> str:
    return hashlib.sha256(texte.encode("utf-8")).hexdigest()


class Cellule:
    def __init__(self, db_path, data_dir, source="app"):
        self.db = Store(db_path)
        self.data_dir = Path(data_dir)
        self.source = source            # inscrit dans chaque événement : page web, run workflows ou terminal

    def close(self):
        self.db.close()

    # ── Événements ────────────────────────────────────────────────────────
    def _evt(self, function_id, action, status, detail="", case_id=None, analysis_id=None, version=None,
             actor="code", mode="DETERMINISTE", refs=None, duration_ms=None):
        self.db.exec(
            "INSERT INTO events(at, case_id, analysis_id, analysis_version, function_id, actor, action, status, detail, refs_json, mode,"
            " duration_ms, source) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            maintenant(), case_id, analysis_id, version, function_id, actor, action, status, detail, dumps(refs or []), mode,
            duration_ms, self.source,
        )

    # ── Sources ───────────────────────────────────────────────────────────
    def _lire_fichier(self, nom):
        chemin = self.data_dir / nom
        texte = chemin.read_text(encoding="utf-8")
        return chemin, texte, json.loads(texte)

    def _nouvel_import(self, kind, chemin, texte, dataset_id):
        n = self.db.un("SELECT COUNT(*) AS n FROM imports")["n"] + 1
        import_id = f"IMP-{n:03d}"
        self.db.exec("INSERT INTO imports VALUES (?,?,?,?,?,?,?)", import_id, kind, chemin.name, _hash_fichier(texte), dataset_id, maintenant(), "{}")
        return import_id

    def _source(self, document_id, document_type, contenu, import_id):
        """Renvoie (etat, source_pk) avec etat : nouveau | identique | modifie."""
        h = rules.empreinte(contenu)
        row = self.db.un("SELECT source_pk FROM sources WHERE document_id = ? AND content_hash = ?", document_id, h)
        if row:
            return "identique", row["source_pk"]
        existe = self.db.un("SELECT 1 FROM sources WHERE document_id = ?", document_id)
        cur = self.db.exec(
            "INSERT INTO sources(document_id, document_type, content_json, content_hash, import_id, received_at) VALUES (?,?,?,?,?,?)",
            document_id, document_type, dumps(contenu), h, import_id, maintenant(),
        )
        return ("modifie" if existe else "nouveau"), cur.lastrowid

    def _derniers(self, document_type) -> dict:
        rows = self.db.tous(
            "SELECT s.document_id, s.content_json FROM sources s JOIN (SELECT document_id, MAX(source_pk) AS pk FROM sources "
            "WHERE document_type = ? GROUP BY document_id) d ON s.source_pk = d.pk ORDER BY s.document_id", document_type)
        return {r["document_id"]: loads(r["content_json"]) for r in rows}

    # ── Import du lot ─────────────────────────────────────────────────────
    def charger_jeu(self, nom_fichier=FICHIER_LOT, seulement=None, kind="lot") -> dict:
        """Charge le lot. `seulement` limite l'import à certaines factures (réimport ciblé)."""
        chemin, texte, jeu = self._lire_fichier(nom_fichier)
        with self.db.transaction():
            import_id = self._nouvel_import(kind, chemin, texte, jeu.get("dataset_id"))
            bilan = {"nouveaux": 0, "identiques": 0, "modifies": 0, "dossiers_crees": [], "reimports": [], "import_id": import_id}
            docs = []
            if seulement is None:
                docs.append(("jeu", "dataset", {k: jeu.get(k) for k in ("dataset_id", "schema_version", "scope", "rules", "as_of")}))
                docs += [(s["supplier_id"], "supplier", s) for s in jeu["suppliers"]]
                docs += [(p["document_id"], "purchase_order", p) for p in jeu["purchase_orders"]]
                docs += [(r["document_id"], "goods_receipt", r) for r in jeu["goods_receipts"]]
                docs += [(h["record_id"], "history", h) for h in jeu.get("processing_history", [])]
                if jeu.get("search_scope"):
                    docs.append(("search_scope", "search_scope", jeu["search_scope"]))
            factures = [f for f in jeu["invoices"] if seulement is None or f["document_id"] in seulement]
            if seulement and not factures:
                raise ActionRefusee(f"Pièce introuvable dans {nom_fichier} : {', '.join(seulement)}")

            for doc_id, typ, contenu in docs:
                etat, _ = self._source(doc_id, typ, contenu, import_id)
                bilan[{"nouveau": "nouveaux", "identique": "identiques", "modifie": "modifies"}[etat]] += 1

            for f in factures:
                etat, pk = self._source(f["document_id"], "invoice", f, import_id)
                if etat == "identique":
                    bilan["identiques"] += 1
                    case = self.db.un("SELECT case_id FROM cases WHERE invoice_source_pk = ?", pk)
                    bilan["reimports"].append(f["document_id"])
                    self._evt(rules.F_TRACABILITE, "Réimport rattaché", "INFO",
                              f"{f['document_id']} déjà reçue avec un contenu identique : rattachée au dossier {case['case_id']}, "
                              "aucun dossier, aucune analyse ni décision créés.", case_id=case["case_id"], refs=[f["document_id"], import_id])
                    continue
                bilan["nouveaux" if etat == "nouveau" else "modifies"] += 1
                case_id = self._creer_dossier(f, pk)
                bilan["dossiers_crees"].append(case_id)
                if etat == "modifie":
                    self._evt(rules.F_LECTURE, "Nouvelle version de pièce", "ATTENTION",
                              f"{f['document_id']} reçue avec un contenu différent : les deux sources sont conservées, "
                              f"dossier distinct {case_id}, doublon à contrôler.", case_id=case_id, refs=[f["document_id"]])

            self.db.exec("UPDATE imports SET summary_json = ? WHERE import_id = ?", dumps(bilan), import_id)
            libelle = "Réimport" if seulement else "Lot reçu"
            self._evt(rules.F_ORCHESTRATEUR, libelle, "OK",
                      f"{chemin.name} : {len(factures)} facture(s) présentée(s), {bilan['nouveaux']} nouvelle(s) pièce(s), "
                      f"{bilan['identiques']} identique(s) déjà reçue(s), {len(bilan['dossiers_crees'])} dossier(s) créé(s).",
                      refs=[import_id])
        return bilan

    def reimporter(self, document_id="F001") -> dict:
        return self.charger_jeu(seulement={document_id}, kind="reimport")

    def _creer_dossier(self, facture, source_pk) -> str:
        base = f"DOS-{facture['document_id']}"
        case_id, n = base, 2
        while self.db.un("SELECT 1 FROM cases WHERE case_id = ?", case_id):
            case_id, n = f"{base}-{n}", n + 1
        cle = rules.cle_metier(facture)
        self.db.exec("INSERT INTO cases VALUES (?,?,?,?,?,?,?)", case_id, facture["document_id"], source_pk,
                     facture.get("supplier_id"), "|".join(str(x) for x in cle), to_minor(facture.get("total_ht", 0)), maintenant())
        self._evt(rules.F_TRACABILITE, "Dossier créé", "OK", f"{case_id} ouvert pour {facture['document_id']}.",
                  case_id=case_id, refs=[facture["document_id"]])
        return case_id

    # ── Complément F005 ───────────────────────────────────────────────────
    def ajouter_complement(self, nom_fichier=FICHIER_COMPLEMENT) -> dict:
        chemin, texte, comp = self._lire_fichier(nom_fichier)
        with self.db.transaction():
            import_id = self._nouvel_import("complement", chemin, texte, comp.get("dataset_id"))
            nouveaux = []
            for p in comp.get("purchase_orders", []):
                if self._source(p["document_id"], "purchase_order", p, import_id)[0] != "identique":
                    nouveaux.append(p["document_id"])
            for r in comp.get("goods_receipts", []):
                if self._source(r["document_id"], "goods_receipt", r, import_id)[0] != "identique":
                    nouveaux.append(r["document_id"])
            if comp.get("search_scope_extension"):
                self._source("search_scope_extension", "search_scope_extension", comp["search_scope_extension"], import_id)
            a = comp["proposed_association"]
            _, pk = self._source(a["association_id"], "association_proposal", a, import_id)
            case = self.db.un("SELECT case_id FROM cases WHERE invoice_document_id = ? ORDER BY created_at LIMIT 1", a["invoice_document_id"])
            case_id = case["case_id"] if case else None
            deja = self.db.un("SELECT status FROM associations WHERE association_id = ?", a["association_id"])
            if not deja:
                self.db.exec("INSERT INTO associations VALUES (?,?,?,?,?,?,?,?,?,?)", a["association_id"], a["invoice_document_id"],
                             a["purchase_order_document_id"], dumps(a.get("goods_receipt_document_ids", [])), "PROPOSED",
                             a.get("reason"), pk, maintenant(), None, None)
            self.db.exec("UPDATE imports SET summary_json = ? WHERE import_id = ?", dumps({"nouveaux": nouveaux}), import_id)
            self._evt(rules.F_LECTURE, "Pièces complémentaires reçues", "OK",
                      (f"{', '.join(nouveaux)} ajoutées sans modifier la facture {a['invoice_document_id']}." if nouveaux
                       else "Pièces déjà reçues : rien de nouveau."), case_id=case_id, refs=nouveaux + [import_id])
            if not deja:
                self._evt(rules.F_RAPPROCHEMENT, "Association proposée", "EN_ATTENTE",
                          f"{a['invoice_document_id']} ↔ {a['purchase_order_document_id']} ↔ {', '.join(a.get('goods_receipt_document_ids', []))} : "
                          "confirmation humaine requise avant toute reprise.", case_id=case_id, refs=[a["association_id"]])
        return {"nouveaux": nouveaux, "association": a["association_id"], "deja_proposee": bool(deja)}

    def confirmer_association(self, association_id, auteur) -> dict:
        auteur = (auteur or "").strip()
        if not auteur:
            raise ActionRefusee("Indiquez votre nom pour confirmer l’association.")
        with self.db.transaction():
            a = self.db.un("SELECT * FROM associations WHERE association_id = ?", association_id)
            if not a:
                raise ActionRefusee("Association inconnue : ajoutez d’abord les pièces F005.")
            if a["status"] == "CONFIRMED":
                raise ActionRefusee(f"Association déjà confirmée par {a['confirmed_by']}.")
            quand = maintenant()
            self.db.exec("UPDATE associations SET status = 'CONFIRMED', confirmed_by = ?, confirmed_at = ? WHERE association_id = ?",
                         auteur, quand, association_id)
            case = self.db.un("SELECT case_id FROM cases WHERE invoice_document_id = ? ORDER BY created_at LIMIT 1", a["invoice_document_id"])
            self._evt(rules.F_VALIDATION, "Association confirmée", "OK",
                      f"{a['invoice_document_id']} ↔ {a['purchase_order_document_id']} confirmée. La facture source n’est pas modifiée.",
                      case_id=case["case_id"] if case else None, actor=f"humain:{auteur}", mode="HUMAIN", refs=[association_id])
        return {"association_id": association_id, "confirmed_by": auteur, "confirmed_at": quand}

    # ── Contrôles ─────────────────────────────────────────────────────────
    def _analyse_courante(self, case_id):
        return self.db.un("SELECT * FROM analyses WHERE case_id = ? ORDER BY version DESC LIMIT 1", case_id)

    def _contexte(self, case) -> rules.Contexte:
        inv = loads(self.db.un("SELECT content_json FROM sources WHERE source_pk = ?", case["invoice_source_pk"])["content_json"])
        jeu = self._derniers("dataset").get("jeu", {})
        assoc = []
        for a in self.db.tous("SELECT * FROM associations WHERE invoice_document_id = ? AND status = 'CONFIRMED'", case["invoice_document_id"]):
            assoc.append({"association_id": a["association_id"], "invoice_document_id": a["invoice_document_id"],
                          "purchase_order_document_id": a["purchase_order_document_id"],
                          "goods_receipt_document_ids": loads(a["goods_receipt_ids_json"]), "status": a["status"],
                          "confirmed_by": a["confirmed_by"], "confirmed_at": a["confirmed_at"]})
        autres = [loads(r["content_json"]) for r in self.db.tous(
            "SELECT s.content_json FROM cases c JOIN sources s ON s.source_pk = c.invoice_source_pk WHERE c.case_id <> ?", case["case_id"])]
        courante = self._analyse_courante(case["case_id"])
        return rules.Contexte(
            invoice=inv,
            suppliers=self._derniers("supplier"),
            purchase_orders=self._derniers("purchase_order"),
            receipts=list(self._derniers("goods_receipt").values()),
            history=list(self._derniers("history").values()),
            search_scope=self._derniers("search_scope").get("search_scope"),
            associations=assoc,
            other_invoices=autres,
            rules=jeu.get("rules") or {},
            analysis_version=(courante["version"] + 1) if courante else 1,
            scope_currency=(jeu.get("scope") or {}).get("currency", "EUR"),
        )

    def _controle_a_blanc(self, case):
        return rules.controler(self._contexte(case))

    def reprise_disponible(self, case_id) -> bool:
        case = self.db.un("SELECT * FROM cases WHERE case_id = ?", case_id)
        courante = self._analyse_courante(case_id)
        return bool(case and courante and self._controle_a_blanc(case).input_hash != courante["input_hash"])

    def lancer_controles(self) -> dict:
        with self.db.transaction():
            cases = self.db.tous("SELECT * FROM cases ORDER BY case_id")
            if not cases:
                raise ActionRefusee("Aucun dossier : chargez d’abord le jeu.")
            ordre = " → ".join(f["nom"] for f in FONCTIONS)
            self._evt(rules.F_ORCHESTRATEUR, "Contrôles lancés", "EN_COURS", f"{len(cases)} dossier(s). Ordre : {ordre}.")
            analyses, inchanges = [], []
            for case in cases:
                controle = self._controle_a_blanc(case)
                courante = self._analyse_courante(case["case_id"])
                if courante and courante["input_hash"] == controle.input_hash:
                    inchanges.append(case["case_id"])
                    continue
                analyses.append(self._persister(case, controle, "controle"))
            c = self.compteurs()
            self._evt(rules.F_ORCHESTRATEUR, "Contrôles terminés", "OK",
                      f"{len(analyses)} analyse(s) produite(s), {len(inchanges)} dossier(s) inchangé(s) non relancé(s).",
                      refs=[a["analysis_id"] for a in analyses])
            self._evt(rules.F_TRACABILITE, "Compteurs mis à jour", "OK", _phrase_compteurs(c))
        return {"analyses": analyses, "inchanges": inchanges, "compteurs": c}

    def reprendre_dossier(self, case_id) -> dict:
        with self.db.transaction():
            case = self.db.un("SELECT * FROM cases WHERE case_id = ?", case_id)
            if not case:
                raise ActionRefusee(f"Dossier inconnu : {case_id}")
            courante = self._analyse_courante(case_id)
            if not courante:
                raise ActionRefusee("Ce dossier n’a pas encore été contrôlé : lancez les contrôles.")
            controle = self._controle_a_blanc(case)
            if controle.input_hash == courante["input_hash"]:
                self._evt(rules.F_ORCHESTRATEUR, "Reprise sans nouveauté", "INFO",
                          f"{case_id} : aucune pièce ni association nouvelle, pas de nouvelle analyse.", case_id=case_id)
                return {"nouvelle_analyse": None, "message": "Aucune donnée nouvelle : la version actuelle reste la référence."}
            self._evt(rules.F_ORCHESTRATEUR, "Reprise du dossier", "EN_COURS",
                      f"{case_id} repris seul : les autres dossiers conservent leur analyse.", case_id=case_id)
            a = self._persister(case, controle, "reprise")
            self._evt(rules.F_TRACABILITE, "Compteurs mis à jour", "OK", _phrase_compteurs(self.compteurs()))
        return {"nouvelle_analyse": a}

    def _persister(self, case, controle: rules.Controle, trigger) -> dict:
        case_id = case["case_id"]
        courante = self._analyse_courante(case_id)
        version = (courante["version"] + 1) if courante else 1
        analysis_id = f"{case_id}-A{version}"
        debut = maintenant()
        refs = {k: rules.empreinte(v) for k, v in controle.sources_utilisees.items()}
        self.db.exec(
            "INSERT INTO analyses(analysis_id, case_id, version, trigger, execution_status, proposed_status, review_status, result_json, "
            "input_hash, input_refs_json, input_snapshot_json, rules_version, error, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            analysis_id, case_id, version, trigger, "EN_COURS", None, REVUE_A_REVOIR, None, controle.input_hash, dumps(refs),
            dumps(controle.sources_utilisees), rules.RULES_VERSION, None, debut)
        self._evt(rules.F_ORCHESTRATEUR, "Contexte transmis", "EN_COURS",
                  f"{case_id} v{version} : {len(refs)} source(s) transmises ({', '.join(sorted(refs))}).",
                  case_id=case_id, analysis_id=analysis_id, version=version, refs=sorted(refs))
        for e in controle.etapes:
            statut = {"OK": "OK", "ATTENTION": "ATTENTION", "BLOQUE": "BLOQUE", "NON_EXECUTEE": "NON_EXECUTEE"}[e.statut]
            self._evt(e.function_id, NOMS_FONCTIONS[e.function_id], statut, e.resume, case_id=case_id, analysis_id=analysis_id,
                      version=version, refs=e.refs, duration_ms=e.duree_ms)

        erreur, result = controle.erreur, controle.result
        if result is not None:
            result = dict(result, analysis_metadata={
                "case_id": case_id, "analysis_id": analysis_id, "analysis_version": version, "rules_version": rules.RULES_VERSION,
                "input_hash": controle.input_hash, "created_at": debut, "control_mode": "DETERMINISTIC_RULES"})
            erreurs = valider_resultat(result, controle.sources_utilisees)
            if erreurs:
                erreur, result = "Résultat refusé par le validateur : " + " ; ".join(erreurs[:5]), None

        if result is None:
            self.db.exec("UPDATE analyses SET execution_status = 'BLOQUE', error = ?, finished_at = ? WHERE analysis_id = ?",
                         erreur, maintenant(), analysis_id)
            self._evt(rules.F_VALIDATION, "Dossier bloqué", "BLOQUE", f"{erreur} Aucun résultat métier inventé.",
                      case_id=case_id, analysis_id=analysis_id, version=version)
            statut, revue = None, REVUE_A_REVOIR
        else:
            statut = result["proposed_status"]
            revue = REVUE_COMPLEMENT if statut == rules.A_COMPLETER else REVUE_A_REVOIR
            self.db.exec("UPDATE analyses SET execution_status = 'TERMINE', proposed_status = ?, review_status = ?, result_json = ?, "
                         "finished_at = ? WHERE analysis_id = ?", statut, revue, dumps(result), maintenant(), analysis_id)
            self._evt(rules.F_VALIDATION, "Dossier prêt pour la revue", "EN_ATTENTE",
                      f"{case_id} v{version} : {rules.LIBELLES_RESULTAT[statut]} · revue {LIBELLES_REVUE[revue]}.",
                      case_id=case_id, analysis_id=analysis_id, version=version)
        precedent = f", v{courante['version']} conservée" if courante else ""
        self._evt(rules.F_TRACABILITE, "Analyse enregistrée", "OK" if result else "BLOQUE",
                  f"{analysis_id} (empreinte {controle.input_hash[:12]}…{precedent}).", case_id=case_id, analysis_id=analysis_id,
                  version=version, refs=[analysis_id])
        return {"analysis_id": analysis_id, "case_id": case_id, "version": version, "proposed_status": statut, "review_status": revue}

    # ── Revue humaine ─────────────────────────────────────────────────────
    def enregistrer_decision(self, case_id, action, auteur, commentaire="") -> dict:
        auteur, commentaire = (auteur or "").strip(), (commentaire or "").strip()
        if action not in DECISIONS:
            raise ActionRefusee("Décision inconnue.")
        if not auteur:
            raise ActionRefusee("Indiquez votre nom : chaque décision est attribuée.")
        with self.db.transaction():
            a = self._analyse_courante(case_id)
            if not a or a["execution_status"] != "TERMINE":
                raise ActionRefusee("Aucune analyse terminée à examiner pour ce dossier.")
            statut = a["proposed_status"]
            if action == "ACCEPTER_ECART":
                if statut not in (rules.ECART, rules.DOUBLON):
                    raise ActionRefusee("Il n’y a pas d’écart à accepter sur cette analyse.")
                if not commentaire:
                    raise ActionRefusee("Un commentaire est obligatoire pour accepter un écart.")
            if action == "REVUE_SANS_ECART" and statut != rules.SANS_ECART:
                raise ActionRefusee("Une revue sans écart n’est possible que si aucun écart n’est détecté.")
            derniere = self.db.un("SELECT * FROM reviews WHERE analysis_id = ? ORDER BY review_pk DESC LIMIT 1", a["analysis_id"])
            if derniere and (derniere["action"], derniere["author"], derniere["comment"] or "") == (action, auteur, commentaire):
                return {"deja_enregistree": True, "review_id": f"R{derniere['review_pk']}", "analysis_id": a["analysis_id"]}
            brouillon = None
            if action == "DEMANDER_PIECE":
                brouillon = expliquer_par_regles(loads(a["result_json"])).get("draft_request") or (
                    f"Bonjour, pouvez-vous nous transmettre les pièces nécessaires au contrôle du dossier {case_id} ? Merci.")
            cur = self.db.exec("INSERT INTO reviews(case_id, analysis_id, action, comment, author, draft_request, created_at) VALUES (?,?,?,?,?,?,?)",
                               case_id, a["analysis_id"], action, commentaire or None, auteur, brouillon, maintenant())
            revue = REVUE_COMPLEMENT if action == "DEMANDER_PIECE" else REVUE_ENREGISTREE
            self.db.exec("UPDATE analyses SET review_status = ? WHERE analysis_id = ?", revue, a["analysis_id"])
            texte = DECISIONS[action] + (f" : « {commentaire} »" if commentaire else "")
            if brouillon:
                texte += ". Brouillon préparé, aucun message envoyé"
            self._evt(rules.F_VALIDATION, "Décision humaine", "OK", texte + ".", case_id=case_id, analysis_id=a["analysis_id"],
                      version=a["version"], actor=f"humain:{auteur}", mode="HUMAIN", refs=[a["analysis_id"]])
        return {"deja_enregistree": False, "review_id": f"R{cur.lastrowid}", "analysis_id": a["analysis_id"], "review_status": revue,
                "draft_request": brouillon}

    # ── Explications ──────────────────────────────────────────────────────
    def expliquer_par_regles(self, case_id) -> dict:
        with self.db.transaction():
            a = self._analyse_courante(case_id)
            if not a or a["execution_status"] != "TERMINE":
                raise ActionRefusee("Aucune analyse terminée à expliquer.")
            result = loads(a["result_json"])
            note = expliquer_par_regles(result)
            erreurs = valider_note(note, result)
            statut = "OK" if not erreurs else "REJETEE"
            cur = self.db.exec("INSERT INTO notes(case_id, analysis_id, mode, status, content_json, errors_json, meta_json, created_at, finished_at)"
                               " VALUES (?,?,?,?,?,?,?,?,?)", case_id, a["analysis_id"], "REGLES", statut, dumps(note), dumps(erreurs),
                               dumps({"mention": MENTION_REGLES}), maintenant(), maintenant())
            self._evt(rules.F_ANALYSE, "Explication par règles", "OK" if not erreurs else "ERREUR",
                      f"Note déterministe pour {case_id} v{a['version']}.", case_id=case_id, analysis_id=a["analysis_id"],
                      version=a["version"], refs=note["evidence_refs"])
        return {"note_id": f"N{cur.lastrowid}", "status": statut, "note": note, "errors": erreurs}

    def preparer_note_pi(self, case_id) -> dict:
        """Ouvre l'enregistrement de l'appel Pi (état réel EN_COURS) et renvoie uniquement les données autorisées."""
        with self.db.transaction():
            a = self._analyse_courante(case_id)
            if not a or a["execution_status"] != "TERMINE":
                raise ActionRefusee("Aucune analyse terminée à expliquer.")
            if self.db.un("SELECT 1 FROM notes WHERE mode = 'PI' AND status = 'EN_COURS'"):
                raise ActionRefusee("Un appel Pi est déjà en cours : une demande à la fois.")
            cur = self.db.exec("INSERT INTO notes(case_id, analysis_id, mode, status, created_at) VALUES (?,?,?,?,?)",
                               case_id, a["analysis_id"], "PI", "EN_COURS", maintenant())
            self._evt(rules.F_ANALYSE, "Appel Pi lancé", "EN_COURS", f"Demande d’explication pour {case_id} v{a['version']}.",
                      case_id=case_id, analysis_id=a["analysis_id"], version=a["version"], mode="PI", actor="pi")
            case = self.db.un("SELECT * FROM cases WHERE case_id = ?", case_id)
            snapshot = loads(a["input_snapshot_json"])
        return {"note_pk": cur.lastrowid, "analysis_id": a["analysis_id"], "version": a["version"], "result": loads(a["result_json"]),
                "facture": snapshot.get(case["invoice_document_id"])}

    def enregistrer_note_pi(self, note_pk, issue) -> dict:
        """`issue` : dict produit par l'adaptateur Pi (status, note, errors, meta)."""
        with self.db.transaction():
            n = self.db.un("SELECT * FROM notes WHERE note_pk = ?", note_pk)
            statut = issue["status"]
            self.db.exec("UPDATE notes SET status = ?, content_json = ?, errors_json = ?, meta_json = ?, finished_at = ? WHERE note_pk = ?",
                         statut, dumps(issue.get("note")) if issue.get("note") is not None else None, dumps(issue.get("errors", [])),
                         dumps(issue.get("meta", {})), maintenant(), note_pk)
            meta = issue.get("meta", {})
            detail = {"OK": "Note Pi validée (aide à relire)", "REJETEE": "Note Pi rejetée par le validateur",
                      "ERREUR": "Appel Pi en échec"}[statut]
            if issue.get("errors"):
                detail += " : " + " ; ".join(issue["errors"][:3])
            detail += f" · modèle {meta.get('model') or 'non disponible'}, durée {meta.get('duration_s', 'non disponible')} s, " \
                      f"{meta.get('launches', 0)} lancement(s). Le résultat calculé reste inchangé."
            self._evt(rules.F_ANALYSE, "Réponse Pi", {"OK": "OK", "REJETEE": "ATTENTION", "ERREUR": "ERREUR"}[statut], detail,
                      case_id=n["case_id"], analysis_id=n["analysis_id"], mode="PI", actor="pi", duration_ms=meta.get("duration_ms"))
        return {"note_id": f"N{note_pk}", "status": statut}

    def enregistrer_jugement(self, note_pk, avis, tour=1, modele="") -> dict:
        """Avis de l'agent juge sur une note validée : une réponse oui ou non par critère de GRILLE_JUGE.

        Le score est la part des critères à « oui ». Il n'agit ni sur le statut, ni sur les montants,
        ni sur la note : il aide la personne qui décide et déclenche au plus une réécriture dans le run.
        """
        n = self.db.un("SELECT * FROM notes WHERE note_pk = ?", note_pk)
        if not n or n["mode"] != "PI" or n["status"] != "OK":
            raise ActionRefusee("Seule une note d’agent validée par l’app peut être jugée.")
        if not isinstance(avis, dict):
            raise ActionRefusee("Avis du juge illisible.")
        if set(avis) == {"error"}:
            raise ActionRefusee(f"Le juge n’a pas répondu : {avis['error']}")
        reponses = []
        for q in GRILLE_JUGE:
            r = avis.get(q["id"])
            if not isinstance(r, dict) or r.get("reponse") not in ("oui", "non") or not isinstance(r.get("raison", ""), str):
                raise ActionRefusee(f"Avis du juge incomplet : critère « {q['critere']} ».")
            reponses.append({"id": q["id"], "critere": q["critere"], "reponse": r["reponse"], "raison": r.get("raison", "")[:300]})
        oui = sum(r["reponse"] == "oui" for r in reponses)
        score = round(oui / len(reponses), 2)
        passe = score >= SEUIL_JUGE
        a_revoir = [r["critere"] for r in reponses if r["reponse"] == "non"]
        with self.db.transaction():
            cur = self.db.exec("INSERT INTO jugements(note_pk, case_id, tour, score, passe, reponses_json, meta_json, created_at) VALUES (?,?,?,?,?,?,?,?)",
                               note_pk, n["case_id"], int(tour), score, int(passe), dumps(reponses), dumps({"model": modele or "modèle du rôle juge"}),
                               maintenant())
            detail = f"Juge : {oui}/{len(reponses)} critères au tour {tour}" + (f" · à revoir : {', '.join(a_revoir)}" if a_revoir else "") + \
                     ". Le résultat calculé reste inchangé."
            self._evt(rules.F_ANALYSE, "Note jugée", "OK" if passe else "ATTENTION", detail, case_id=n["case_id"],
                      analysis_id=n["analysis_id"], mode="PI", actor="juge")
        return {"jugement_id": f"J{cur.lastrowid}", "score": score, "oui": oui, "sur": len(reponses), "passe": passe,
                "remarques": [f"{r['critere']} : {r['raison']}" for r in reponses if r["reponse"] == "non"]}

    def nettoyer_appels_pi_orphelins(self):
        """Au démarrage : un appel resté EN_COURS vient d'un arrêt du serveur, il est marqué en erreur."""
        with self.db.transaction():
            for n in self.db.tous("SELECT note_pk, case_id, analysis_id FROM notes WHERE status = 'EN_COURS'"):
                self.db.exec("UPDATE notes SET status = 'ERREUR', errors_json = ?, finished_at = ? WHERE note_pk = ?",
                             dumps(["Appel interrompu par l’arrêt de l’application."]), maintenant(), n["note_pk"])
                self._evt(rules.F_ANALYSE, "Appel Pi interrompu", "ERREUR", "Appel interrompu par l’arrêt de l’application.",
                          case_id=n["case_id"], analysis_id=n["analysis_id"], mode="PI", actor="pi")

    # ── Lecture pour l'interface ──────────────────────────────────────────
    def compteurs(self) -> dict:
        lignes = self.db.tous(
            "SELECT c.case_id, c.total_ht_minor, a.execution_status, a.proposed_status FROM cases c LEFT JOIN analyses a "
            "ON a.case_id = c.case_id AND a.version = (SELECT MAX(version) FROM analyses x WHERE x.case_id = c.case_id)")
        sans = sum(1 for l in lignes if l["proposed_status"] == rules.SANS_ECART)
        termines = sum(1 for l in lignes if l["execution_status"] == "TERMINE")
        return {
            "dossiers": len(lignes),
            "total_ht_minor": sum(l["total_ht_minor"] for l in lignes),
            "sans_ecart": sans,
            "a_examiner_ou_completer": termines - sans,
            "bloques": sum(1 for l in lignes if l["execution_status"] == "BLOQUE"),
            "a_traiter": sum(1 for l in lignes if l["execution_status"] is None),
        }

    def dossiers(self) -> list:
        sortie = []
        fournisseurs = self._derniers("supplier")
        for c in self.db.tous("SELECT * FROM cases ORDER BY case_id"):
            a = self._analyse_courante(c["case_id"])
            result = loads(a["result_json"]) if a and a["result_json"] else None
            assoc = self.db.un("SELECT status FROM associations WHERE invoice_document_id = ? ORDER BY proposed_at DESC LIMIT 1",
                               c["invoice_document_id"])
            sortie.append({
                "case_id": c["case_id"],
                "invoice_document_id": c["invoice_document_id"],
                "supplier_id": c["supplier_id"],
                "fournisseur": (fournisseurs.get(c["supplier_id"]) or {}).get("display_name", c["supplier_id"]),
                "total_ht_minor": c["total_ht_minor"],
                "version": a["version"] if a else None,
                "versions": self.db.un("SELECT COUNT(*) AS n FROM analyses WHERE case_id = ?", c["case_id"])["n"],
                "execution_status": a["execution_status"] if a else "A_TRAITER",
                "proposed_status": a["proposed_status"] if a else None,
                "review_status": a["review_status"] if a else None,
                "next_action": result["next_action"] if result else (a["error"] if a else "Lancer les contrôles."),
                "anomalies": [x["code"] for x in result["anomalies"]] if result else [],
                "association": assoc["status"] if assoc else None,
                "reprise_disponible": bool(a) and self.reprise_disponible(c["case_id"]),
            })
        return sortie

    def dossier(self, case_id) -> dict:
        c = self.db.un("SELECT * FROM cases WHERE case_id = ?", case_id)
        if not c:
            raise ActionRefusee(f"Dossier inconnu : {case_id}")
        analyses = []
        for a in self.db.tous("SELECT * FROM analyses WHERE case_id = ? ORDER BY version DESC", case_id):
            analyses.append({k: a[k] for k in ("analysis_id", "version", "trigger", "execution_status", "proposed_status", "review_status",
                                                "input_hash", "rules_version", "error", "created_at", "finished_at")}
                            | {"result": loads(a["result_json"]), "input_refs": loads(a["input_refs_json"]),
                               "sources": loads(a["input_snapshot_json"])})
        reviews = [dict(r) | {"review_id": f"R{r['review_pk']}"} for r in self.db.tous("SELECT * FROM reviews WHERE case_id = ? ORDER BY review_pk", case_id)]
        notes = [{"note_id": f"N{n['note_pk']}", "analysis_id": n["analysis_id"], "mode": n["mode"], "status": n["status"],
                  "note": loads(n["content_json"]), "errors": loads(n["errors_json"]) or [], "meta": loads(n["meta_json"]) or {},
                  "created_at": n["created_at"], "finished_at": n["finished_at"],
                  "jugements": [{"jugement_id": f"J{j['jugement_pk']}", "tour": j["tour"], "score": j["score"], "passe": bool(j["passe"]),
                                 "reponses": loads(j["reponses_json"]), "meta": loads(j["meta_json"]) or {}, "created_at": j["created_at"]}
                                for j in self.db.tous("SELECT * FROM jugements WHERE note_pk = ? ORDER BY jugement_pk", n["note_pk"])]}
                 for n in self.db.tous("SELECT * FROM notes WHERE case_id = ? ORDER BY note_pk", case_id)]
        assocs = [dict(a) | {"goods_receipt_document_ids": loads(a["goods_receipt_ids_json"])}
                  for a in self.db.tous("SELECT * FROM associations WHERE invoice_document_id = ?", c["invoice_document_id"])]
        facture = loads(self.db.un("SELECT content_json FROM sources WHERE source_pk = ?", c["invoice_source_pk"])["content_json"])
        courante = analyses[0] if analyses else None
        decisions = []
        if courante and courante["execution_status"] == "TERMINE":
            st = courante["proposed_status"]
            decisions = ["DEMANDER_PIECE"] + (["ACCEPTER_ECART"] if st in (rules.ECART, rules.DOUBLON) else []) + \
                        (["REVUE_SANS_ECART"] if st == rules.SANS_ECART else [])
        return {
            "case": dict(c), "facture": facture, "analyses": analyses, "reviews": reviews, "notes": notes, "associations": assocs,
            "decisions_possibles": [{"action": d, "libelle": DECISIONS[d]} for d in decisions],
            "reprise_disponible": bool(courante) and self.reprise_disponible(case_id),
            "events": self.journal(case_id),
        }

    def journal(self, case_id=None, limite=1000) -> list:
        if case_id:
            rows = self.db.tous("SELECT * FROM events WHERE case_id = ? ORDER BY event_pk DESC LIMIT ?", case_id, limite)
        else:
            rows = self.db.tous("SELECT * FROM events ORDER BY event_pk DESC LIMIT ?", limite)
        return [dict(r) | {"refs": loads(r["refs_json"]), "fonction": NOMS_FONCTIONS.get(r["function_id"], r["function_id"])} for r in rows]

    def evenements_depuis(self, depuis=0, limite=2000) -> list:
        """Événements postérieurs à event_pk = depuis, du plus ancien au plus récent (onglet « Le bureau »)."""
        rows = self.db.tous("SELECT * FROM events WHERE event_pk > ? ORDER BY event_pk DESC LIMIT ?", depuis, limite)
        return [dict(r) | {"refs": loads(r["refs_json"]), "fonction": NOMS_FONCTIONS.get(r["function_id"], r["function_id"])}
                for r in reversed(rows)]

    def etat_fonctions(self) -> list:
        sortie = []
        for f in [ORCHESTRATEUR] + FONCTIONS:
            e = self.db.un("SELECT * FROM events WHERE function_id = ? ORDER BY event_pk DESC LIMIT 1", f["id"])
            sortie.append(dict(f) | {"dernier": dict(e) if e else None,
                                     "nb": self.db.un("SELECT COUNT(*) AS n FROM events WHERE function_id = ?", f["id"])["n"]})
        return sortie

    def pieces(self) -> dict:
        rows = self.db.tous("SELECT document_type, COUNT(DISTINCT document_id) AS n, COUNT(*) AS versions FROM sources GROUP BY document_type")
        return {r["document_type"]: {"documents": r["n"], "versions": r["versions"]} for r in rows}

    def dernier_appel_pi(self) -> dict | None:
        n = self.db.un("SELECT * FROM notes WHERE mode = 'PI' AND status <> 'EN_COURS' ORDER BY note_pk DESC LIMIT 1")
        if not n:
            return None
        return {"case_id": n["case_id"], "status": n["status"], "finished_at": n["finished_at"], "meta": loads(n["meta_json"]) or {},
                "errors": loads(n["errors_json"]) or []}

    def appels_pi(self) -> list:
        return [{"note_id": f"N{n['note_pk']}", "case_id": n["case_id"], "analysis_id": n["analysis_id"], "status": n["status"],
                 "created_at": n["created_at"], "finished_at": n["finished_at"], "meta": loads(n["meta_json"]) or {},
                 "errors": loads(n["errors_json"]) or []}
                for n in self.db.tous("SELECT * FROM notes WHERE mode = 'PI' ORDER BY note_pk DESC")]

    def etat(self) -> dict:
        return {
            "pieces": self.pieces(),
            "compteurs": self.compteurs(),
            "fonctions": self.etat_fonctions(),
            "dossiers": self.dossiers(),
            "jeu_charge": bool(self.db.un("SELECT 1 FROM imports WHERE kind = 'lot'")),
            "complement_charge": bool(self.db.un("SELECT 1 FROM imports WHERE kind = 'complement'")),
            "associations": [dict(a) for a in self.db.tous("SELECT association_id, invoice_document_id, status, confirmed_by, confirmed_at FROM associations")],
            "pi_en_cours": bool(self.db.un("SELECT 1 FROM notes WHERE mode = 'PI' AND status = 'EN_COURS'")),
            "rules_version": rules.RULES_VERSION,
        }

    # ── Export ────────────────────────────────────────────────────────────
    def export_dossier(self, case_id) -> dict:
        d = self.dossier(case_id)
        return {"export": "dossier", "genere_le": maintenant(), "rules_version": rules.RULES_VERSION,
                "avertissement": "Données fictives. « Rapproché sans écart détecté » ne vaut pas validation de paiement.", **d}

    def export_lot(self) -> dict:
        jeu = self._derniers("dataset").get("jeu", {})
        return {
            "export": "lot", "genere_le": maintenant(), "dataset_id": jeu.get("dataset_id"), "rules_version": rules.RULES_VERSION,
            "avertissement": "Données fictives. Les montants signalés ne sont ni des économies ni une estimation du risque.",
            "compteurs": self.compteurs(),
            "dossiers": [self.export_dossier(c["case_id"]) for c in self.db.tous("SELECT case_id FROM cases ORDER BY case_id")],
            "imports": [dict(i) | {"summary": loads(i["summary_json"])} for i in self.db.tous("SELECT * FROM imports ORDER BY import_id")],
        }

    # ── Remise à zéro ─────────────────────────────────────────────────────
    def reinitialiser(self):
        pi = self.db.lire_meta("pi_config")
        self.db.vider()
        if pi:
            self.db.ecrire_meta("pi_config", pi)
        self._evt(rules.F_ORCHESTRATEUR, "Base de démonstration remise à zéro", "INFO", "Toutes les données de démonstration ont été effacées.")


def _phrase_compteurs(c: dict) -> str:
    return (f"{c['dossiers']} dossier(s), {format_eur(c['total_ht_minor'])} HT, {c['sans_ecart']} sans écart détecté, "
            f"{c['a_examiner_ou_completer']} à examiner ou compléter" + (f", {c['bloques']} bloqué(s)" if c["bloques"] else "") + ".")
