"""Règles déterministes de contrôle d'une facture (rapprochement en trois pièces).

Fonctions pures : aucune base, aucune IA, aucun réseau.
Chaque fonction métier renvoie une Etape ; `controler` les enchaîne et produit le
résultat au contrat `schemas/resultat-controle.schema.json` (sans analysis_metadata,
ajoutées par l'orchestrateur).
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from dataclasses import dataclass, field
from decimal import Decimal

from .money import MontantInvalide, format_eur, format_qty, to_decimal, to_minor

RULES_VERSION = "regles-demo-2026-11-25.1"

# ── Résultats métier ──────────────────────────────────────────────────────
SANS_ECART = "RAPPROCHE_SANS_ECART_DETECTE"
ECART = "ECART_A_EXAMINER"
DOUBLON = "DOUBLON_POTENTIEL_A_EXAMINER"
A_COMPLETER = "A_COMPLETER"

LIBELLES_RESULTAT = {
    SANS_ECART: "Rapproché sans écart détecté",
    ECART: "Écart à examiner",
    DOUBLON: "Doublon potentiel à examiner",
    A_COMPLETER: "À compléter",
}

# ── Codes d'anomalie ──────────────────────────────────────────────────────
COMMANDE_NON_RETROUVEE = "COMMANDE_NON_RETROUVEE_DANS_EXPORT"
FOURNISSEUR_NON_REFERENCE = "FOURNISSEUR_NON_REFERENCE"
FOURNISSEUR_COMMANDE_DIFFERENT = "FOURNISSEUR_DIFFERENT_DE_LA_COMMANDE"
ARTICLE_ABSENT_COMMANDE = "ARTICLE_ABSENT_DE_LA_COMMANDE"
PRIX_SUP = "PRIX_UNITAIRE_SUPERIEUR_COMMANDE"
PRIX_INF = "PRIX_UNITAIRE_INFERIEUR_COMMANDE"
QTE_SUP_COMMANDE = "QUANTITE_FACTUREE_SUPERIEURE_COMMANDE"
QTE_SUP_RECEPTION = "QUANTITE_FACTUREE_SUPERIEURE_RECEPTION_ENREGISTREE"
DEVISE_NON_CONFORME = "DEVISE_NON_CONFORME"
ERREUR_CALCUL_LIGNE = "ERREUR_CALCUL_LIGNE"
ERREUR_TOTAL = "ERREUR_TOTAL_FACTURE"
DOUBLON_POTENTIEL = "DOUBLON_POTENTIEL"

CODES_A_COMPLETER = {COMMANDE_NON_RETROUVEE, FOURNISSEUR_NON_REFERENCE}

PROCHAINES_ACTIONS = {
    COMMANDE_NON_RETROUVEE: "Demander la commande ou qualifier un achat hors commande avec le métier.",
    FOURNISSEUR_NON_REFERENCE: "Demander le rattachement du fournisseur au référentiel.",
    FOURNISSEUR_COMMANDE_DIFFERENT: "Vérifier le fournisseur de la commande avec les Achats.",
    ARTICLE_ABSENT_COMMANDE: "Vérifier l’article facturé avec les Achats.",
    PRIX_SUP: "Demander le justificatif du prix ou l’avenant aux Achats.",
    PRIX_INF: "Vérifier le prix facturé avec les Achats avant décision.",
    QTE_SUP_COMMANDE: "Demander la justification de la quantité facturée au-delà de la commande.",
    QTE_SUP_RECEPTION: "Vérifier la réception ou le reliquat auprès du responsable. Ne pas conclure à une absence de livraison.",
    DEVISE_NON_CONFORME: "Vérifier la devise avec le fournisseur.",
    ERREUR_CALCUL_LIGNE: "Demander une facture corrigée au fournisseur.",
    ERREUR_TOTAL: "Demander une facture corrigée au fournisseur.",
}
ACTION_DOUBLON_HISTORIQUE = "Examiner les deux enregistrements et le document historique avant décision."
ACTION_DOUBLON_FACTURES = "Examiner les deux enregistrements avant décision."
ACTION_SANS_ECART_V1 = "Préparer le dossier pour validation humaine."
ACTION_SANS_ECART_REPRISE = "Préparer la nouvelle analyse pour revue humaine."

# Identifiants des fonctions de la cellule (cartes de l'interface)
F_LECTURE = "lecture"
F_REFERENTIEL = "referentiel"
F_RAPPROCHEMENT = "rapprochement"
F_COHERENCE = "coherence"
F_ANALYSE = "analyse"
F_VALIDATION = "validation"
F_TRACABILITE = "tracabilite"
F_ORCHESTRATEUR = "orchestrateur"


class DonneeInvalide(Exception):
    """Donnée structurellement invalide : les contrôles concernés sont bloqués."""


# ── Outils ────────────────────────────────────────────────────────────────

def normaliser_numero(numero: str) -> str:
    """Majuscules, sans espaces ni tirets, zéros initiaux conservés."""
    return re.sub(r"[\s\-]", "", numero).upper()


def cle_metier(doc: dict) -> tuple:
    numero = doc.get("normalized_invoice_number") if "invoice_number" not in doc else normaliser_numero(doc["invoice_number"])
    return (doc.get("supplier_id"), numero, doc.get("currency"))


def resoudre_pointeur(doc, pointeur: str):
    """JSON Pointer (RFC 6901) relatif au document. Lève KeyError si absent."""
    if pointeur in ("", "/"):
        return doc
    courant = doc
    for jeton in pointeur.lstrip("/").split("/"):
        jeton = jeton.replace("~1", "/").replace("~0", "~")
        if isinstance(courant, list):
            if not jeton.isdigit() or int(jeton) >= len(courant):
                raise KeyError(pointeur)
            courant = courant[int(jeton)]
        elif isinstance(courant, dict):
            if jeton not in courant:
                raise KeyError(pointeur)
            courant = courant[jeton]
        else:
            raise KeyError(pointeur)
    return courant


def empreinte(objet) -> str:
    texte = json.dumps(objet, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(texte.encode("utf-8")).hexdigest()


def _compact(source_id: str) -> str:
    return re.sub(r"[^A-Za-z0-9_]", "", source_id).upper()


def _nombre(valeur) -> bool:
    return isinstance(valeur, (int, float, str)) and not isinstance(valeur, bool)


class Preuves:
    """Preuves résolues sur les sources réelles : la valeur est toujours relue dans la source."""

    def __init__(self):
        self.items: list[dict] = []
        self._par_cle: dict[tuple, str] = {}
        self._ids: set[str] = set()

    def ajouter(self, source_id: str, contenu: dict, chemin: str, etiquette: str) -> str:
        cle = (source_id, chemin)
        if cle in self._par_cle:
            return self._par_cle[cle]
        valeur = resoudre_pointeur(contenu, chemin)
        base = f"{_compact(source_id)}_{etiquette}"
        eid, n = base, 2
        while eid in self._ids:
            eid, n = f"{base}_{n}", n + 1
        self._ids.add(eid)
        self._par_cle[cle] = eid
        self.items.append({"evidence_id": eid, "source_id": source_id, "field_path": chemin, "observed_value": valeur})
        return eid


# ── Contexte et sorties ───────────────────────────────────────────────────

@dataclass
class Contexte:
    invoice: dict
    suppliers: dict = field(default_factory=dict)          # supplier_id -> fiche
    purchase_orders: dict = field(default_factory=dict)    # document_id -> commande
    receipts: list = field(default_factory=list)           # réceptions
    history: list = field(default_factory=list)            # historique de traitement
    search_scope: dict | None = None                       # périmètre de l'export
    associations: list = field(default_factory=list)       # associations CONFIRMÉES pour cette facture
    other_invoices: list = field(default_factory=list)     # autres factures reçues (autres dossiers)
    rules: dict = field(default_factory=dict)              # règles du jeu (tolérances)
    analysis_version: int = 1
    scope_currency: str = "EUR"


@dataclass
class Etape:
    function_id: str
    statut: str           # OK | ATTENTION | BLOQUE | NON_EXECUTEE
    resume: str
    refs: list = field(default_factory=list)
    duree_ms: float = 0.0


@dataclass
class Controle:
    result: dict | None
    etapes: list
    bloque: bool
    erreur: str | None
    sources_utilisees: dict
    input_hash: str


class _Travail:
    """État de travail partagé entre les fonctions pendant un contrôle."""

    def __init__(self, ctx: Contexte):
        self.ctx = ctx
        self.inv = ctx.invoice
        self.inv_id = ctx.invoice.get("document_id", "?")
        self.preuves = Preuves()
        self.checks: list[dict] = []
        self.anomalies: list[dict] = []
        self.montants: dict[str, int] = {}
        self.quantites: dict[str, Decimal] = {}
        self.utilisees: dict[str, dict] = {}
        self.commande: dict | None = None
        self.receptions: list[dict] = []
        self.doublon_historique = False
        self.multi = len(ctx.invoice.get("lines") or []) > 1

    # sources
    def utiliser(self, source_id: str, contenu: dict) -> dict:
        self.utilisees[source_id] = contenu
        return contenu

    def p(self, source_id: str, contenu: dict, chemin: str, etiquette: str) -> str:
        self.utiliser(source_id, contenu)
        return self.preuves.ajouter(source_id, contenu, chemin, etiquette)

    def ligne(self, i: int, etiquette: str) -> str:
        return f"L{i + 1}_{etiquette}" if self.multi else etiquette

    def check(self, check_id: str, statut: str, detail: str, refs: list):
        self.checks.append({"check_id": check_id, "status": statut, "detail": detail, "evidence_refs": _uniques(refs)})

    def anomalie(self, code: str, detail: str, refs: list):
        self.anomalies.append({"code": code, "detail": detail, "evidence_refs": _uniques(refs)})

    def ajouter_montant(self, cle: str, minor: int):
        self.montants[cle] = self.montants.get(cle, 0) + minor

    def ajouter_quantite(self, cle: str, valeur: Decimal):
        self.quantites[cle] = self.quantites.get(cle, Decimal(0)) + valeur


def _uniques(refs):
    vus, sortie = set(), []
    for r in refs:
        if r and r not in vus:
            vus.add(r)
            sortie.append(r)
    return sortie


# ── 01 Lecture et qualification ───────────────────────────────────────────

def _verifier_structure_facture(inv: dict) -> list[str]:
    erreurs = []
    for champ in ("document_id", "supplier_id", "invoice_number", "currency"):
        if not isinstance(inv.get(champ), str) or not inv.get(champ):
            erreurs.append(f"/{champ}")
    if "purchase_order_ref" not in inv or not (inv["purchase_order_ref"] is None or isinstance(inv["purchase_order_ref"], str)):
        erreurs.append("/purchase_order_ref")
    lignes = inv.get("lines")
    if not isinstance(lignes, list) or not lignes:
        erreurs.append("/lines")
    else:
        for i, ligne in enumerate(lignes):
            if not isinstance(ligne, dict):
                erreurs.append(f"/lines/{i}")
                continue
            if not isinstance(ligne.get("item_code"), str):
                erreurs.append(f"/lines/{i}/item_code")
            for champ in ("quantity", "unit_price_ht", "line_amount_ht"):
                try:
                    to_minor(ligne.get(champ)) if champ != "quantity" else to_decimal(ligne.get(champ))
                except MontantInvalide:
                    erreurs.append(f"/lines/{i}/{champ}")
    try:
        to_minor(inv.get("total_ht"))
    except MontantInvalide:
        erreurs.append("/total_ht")
    return erreurs


def lecture_qualification(t: _Travail) -> Etape:
    erreurs = _verifier_structure_facture(t.inv)
    if erreurs:
        raise DonneeInvalide(f"{t.inv_id} : champs invalides ou manquants {', '.join(erreurs)}")
    t.utiliser(t.inv_id, t.inv)
    total = t.p(t.inv_id, t.inv, "/total_ht", "TOTAL")
    numero = normaliser_numero(t.inv["invoice_number"])
    fourni = t.inv.get("normalized_invoice_number")
    note = "" if fourni in (None, numero) else f" (numéro normalisé fourni {fourni} différent du calcul {numero})"
    t.check("STRUCTURE_FACTURE", "PASS", f"Facture lisible : {len(t.inv['lines'])} ligne(s), total {format_eur(to_minor(t.inv['total_ht']))} HT.", [total])
    return Etape(F_LECTURE, "OK", f"Pièce {t.inv_id} qualifiée, numéro normalisé {numero}{note}", [total])


# ── 02 Référentiel fournisseur ────────────────────────────────────────────

def referentiel_fournisseur(t: _Travail) -> Etape:
    sid = t.inv["supplier_id"]
    ref_facture = t.p(t.inv_id, t.inv, "/supplier_id", "SUPPLIER")
    fiche = t.ctx.suppliers.get(sid)
    if fiche is None:
        t.check("FOURNISSEUR_REFERENCE", "FAIL", f"Fournisseur {sid} absent du référentiel.", [ref_facture])
        t.anomalie(FOURNISSEUR_NON_REFERENCE, f"Le fournisseur {sid} n’est pas dans le référentiel fourni.", [ref_facture])
        return Etape(F_REFERENTIEL, "ATTENTION", f"Fournisseur {sid} non référencé : complément nécessaire", [ref_facture])
    ref_fiche = t.p(sid, fiche, "/supplier_id", "ID")
    nom = fiche.get("display_name", sid)
    t.check("FOURNISSEUR_REFERENCE", "PASS", f"Fournisseur {sid} rattaché au référentiel ({nom}).", [ref_facture, ref_fiche])
    return Etape(F_REFERENTIEL, "OK", f"Rattaché à {sid} · {nom}", [ref_facture, ref_fiche])


# ── 03 Rapprochement achats ───────────────────────────────────────────────

def _verifier_structure_commande(po: dict) -> None:
    if not isinstance(po.get("lines"), list) or not po["lines"]:
        raise DonneeInvalide(f"{po.get('document_id', '?')} : /lines invalide")
    for i, ligne in enumerate(po["lines"]):
        try:
            to_decimal(ligne["quantity"])
            to_minor(ligne["unit_price_ht"])
            if not isinstance(ligne["item_code"], str):
                raise MontantInvalide("item_code")
        except (KeyError, TypeError, MontantInvalide) as exc:
            raise DonneeInvalide(f"{po.get('document_id', '?')} : /lines/{i} invalide") from exc


def _verifier_structure_reception(rec: dict) -> None:
    for i, ligne in enumerate(rec.get("lines") or []):
        try:
            to_decimal(ligne["received_quantity"])
            if not isinstance(ligne["item_code"], str):
                raise MontantInvalide("item_code")
        except (KeyError, TypeError, MontantInvalide) as exc:
            raise DonneeInvalide(f"{rec.get('document_id', '?')} : /lines/{i} invalide") from exc


def _preuves_perimetre(t: _Travail, cle: str, etiquette: str) -> list:
    scope = t.ctx.search_scope
    if scope and cle in scope:
        return [t.p("search_scope", scope, f"/{cle}", etiquette)]
    return []


def rapprochement_achats(t: _Travail) -> Etape:
    ref_po = t.p(t.inv_id, t.inv, "/purchase_order_ref", "PO_REF")
    po_id = t.inv.get("purchase_order_ref")
    refs_lien = [ref_po]

    association = None
    if not po_id:
        for assoc in t.ctx.associations:
            if assoc.get("status") == "CONFIRMED" and assoc.get("invoice_document_id") == t.inv_id:
                association = assoc
                break
        if association:
            aid = association["association_id"]
            po_id = association["purchase_order_document_id"]
            refs_lien += [
                t.p(aid, association, "/purchase_order_document_id", "PO"),
                t.p(aid, association, "/status", "STATUS"),
                t.p(aid, association, "/confirmed_by", "CONFIRMED_BY"),
            ]

    if not po_id or po_id not in t.ctx.purchase_orders:
        refs = refs_lien + _preuves_perimetre(t, "purchase_order_document_ids", "PO_IDS")
        if not po_id:
            detail = "Aucune commande associée à la facture dans l’export (référence de commande vide)."
        else:
            detail = f"La commande {po_id} citée par la facture n’apparaît pas dans l’export."
        t.check("COMMANDE_RETROUVEE", "FAIL", detail, refs)
        t.anomalie(COMMANDE_NON_RETROUVEE, detail + " Cela ne prouve pas l’absence de commande dans l’entreprise.", refs)
        for check_id in ("FOURNISSEUR_COMMANDE", "ARTICLE_COMMANDE", "PRIX_COMMANDE", "QUANTITE_COMMANDE", "RECEPTION"):
            t.check(check_id, "NOT_EVALUATED", "Non évalué : aucune commande rapprochée.", [])
        return Etape(F_RAPPROCHEMENT, "ATTENTION", "Commande non retrouvée dans l’export : dossier à compléter", refs)

    po = t.ctx.purchase_orders[po_id]
    _verifier_structure_commande(po)
    t.commande = t.utiliser(po_id, po)
    ref_po_id = t.p(po_id, po, "/document_id", "ID")
    via = f" via l’association confirmée {association['association_id']}" if association else ""
    t.check("COMMANDE_RETROUVEE", "PASS", f"Commande {po_id} retrouvée{via}.", refs_lien + [ref_po_id])

    # Fournisseur de la commande
    ref_inv_sup = t.p(t.inv_id, t.inv, "/supplier_id", "SUPPLIER")
    ref_po_sup = t.p(po_id, po, "/supplier_id", "SUPPLIER")
    if po.get("supplier_id") == t.inv["supplier_id"]:
        t.check("FOURNISSEUR_COMMANDE", "PASS", "Même fournisseur sur la facture et la commande.", [ref_inv_sup, ref_po_sup])
    else:
        t.check("FOURNISSEUR_COMMANDE", "FAIL", "Fournisseur différent entre facture et commande.", [ref_inv_sup, ref_po_sup])
        t.anomalie(FOURNISSEUR_COMMANDE_DIFFERENT, f"Facture {t.inv['supplier_id']}, commande {po.get('supplier_id')}.", [ref_inv_sup, ref_po_sup])

    # Réceptions liées : par la commande, ou désignées par l'association confirmée
    ids_assoc = set(association.get("goods_receipt_document_ids") or []) if association else set()
    for rec in t.ctx.receipts:
        if rec.get("purchase_order_ref") == po_id or rec.get("document_id") in ids_assoc:
            _verifier_structure_reception(rec)
            t.receptions.append(rec)

    tol_prix = to_decimal(t.ctx.rules.get("price_tolerance_percent", 0))
    tol_qte = to_decimal(t.ctx.rules.get("quantity_tolerance", 0))
    ecarts = 0
    for i, ligne in enumerate(t.inv["lines"]):
        q = to_decimal(ligne["quantity"])
        prix_f = to_decimal(ligne["unit_price_ht"])
        ref_item = t.p(t.inv_id, t.inv, f"/lines/{i}/item_code", t.ligne(i, "ITEM"))
        ref_qte = t.p(t.inv_id, t.inv, f"/lines/{i}/quantity", t.ligne(i, "QTY"))
        ref_prix = t.p(t.inv_id, t.inv, f"/lines/{i}/unit_price_ht", t.ligne(i, "PRICE"))

        j = next((k for k, l in enumerate(po["lines"]) if l.get("item_code") == ligne["item_code"]), None)
        if j is None:
            t.check("ARTICLE_COMMANDE", "FAIL", f"Article {ligne['item_code']} absent de la commande {po_id}.", [ref_item])
            t.anomalie(ARTICLE_ABSENT_COMMANDE, f"Article {ligne['item_code']} facturé mais absent de la commande {po_id}.", [ref_item])
            ecarts += 1
            continue
        lpo = po["lines"][j]
        ref_po_item = t.p(po_id, po, f"/lines/{j}/item_code", t.ligne(i, "ITEM"))
        t.check("ARTICLE_COMMANDE", "PASS", f"Article {ligne['item_code']} présent sur la commande.", [ref_item, ref_po_item])

        # Prix
        prix_c = to_decimal(lpo["unit_price_ht"])
        ref_po_prix = t.p(po_id, po, f"/lines/{j}/unit_price_ht", t.ligne(i, "PRICE"))
        ecart_prix = prix_f - prix_c
        if abs(ecart_prix) <= prix_c * tol_prix / 100:
            t.check("PRIX_COMMANDE", "PASS", f"Prix unitaire identique : {format_eur(to_minor(prix_f))} HT.", [ref_prix, ref_po_prix])
        else:
            ecarts += 1
            montant_f = to_minor(q * prix_f)
            montant_c = to_minor(q * prix_c)
            diff = montant_f - montant_c
            t.ajouter_montant("invoice_amount", montant_f)
            t.ajouter_montant("ordered_amount_for_billed_quantity", montant_c)
            t.ajouter_montant("price_difference", diff)
            refs = [ref_prix, ref_po_prix, ref_qte]
            sens = "supérieur" if ecart_prix > 0 else "inférieur"
            t.check("PRIX_COMMANDE", "FAIL", f"Prix unitaire de la facture {sens} à la commande.", refs)
            t.anomalie(
                PRIX_SUP if ecart_prix > 0 else PRIX_INF,
                f"{format_qty(q)} unités à {format_eur(to_minor(prix_f))} HT facturées contre {format_eur(to_minor(prix_c))} HT commandés : "
                f"écart de {format_eur(abs(diff))} HT sur la quantité facturée.",
                refs,
            )

        # Quantité au regard de la commande
        q_c = to_decimal(lpo["quantity"])
        ref_po_qte = t.p(po_id, po, f"/lines/{j}/quantity", t.ligne(i, "QTY"))
        if q <= q_c + tol_qte:
            t.check("QUANTITE_COMMANDE", "PASS", f"{format_qty(q)} unités facturées pour {format_qty(q_c)} commandées.", [ref_qte, ref_po_qte])
        else:
            ecarts += 1
            depassement = q - q_c
            t.ajouter_quantite("quantity_above_order", depassement)
            t.ajouter_montant("amount_above_order", to_minor(depassement * prix_f))
            t.check("QUANTITE_COMMANDE", "FAIL", f"{format_qty(q)} unités facturées pour {format_qty(q_c)} commandées.", [ref_qte, ref_po_qte])
            t.anomalie(QTE_SUP_COMMANDE, f"{format_qty(depassement)} unités facturées au-delà de la commande.", [ref_qte, ref_po_qte])

        # Réception enregistrée
        recu = Decimal(0)
        refs_rec = []
        for rec in t.receptions:
            for k, lr in enumerate(rec.get("lines") or []):
                if lr.get("item_code") == ligne["item_code"]:
                    recu += to_decimal(lr["received_quantity"])
                    refs_rec.append(t.p(rec["document_id"], rec, f"/lines/{k}/received_quantity", t.ligne(i, "QTY")))
        if not refs_rec:
            refs_rec = _preuves_perimetre(t, "goods_receipt_document_ids", "REC_IDS")
        if recu >= q - tol_qte:
            t.check("RECEPTION", "PASS", f"{format_qty(q)} unités facturées et {format_qty(recu)} unités enregistrées comme reçues.", [ref_qte] + refs_rec)
        else:
            ecarts += 1
            manque = q - recu
            t.ajouter_quantite("invoiced_quantity", q)
            t.ajouter_quantite("received_quantity", recu)
            t.ajouter_quantite("unmatched_quantity", manque)
            t.ajouter_montant("unmatched_amount", to_minor(manque * prix_f))
            refs = [ref_qte] + refs_rec + [ref_prix]
            t.check("RECEPTION", "FAIL", f"{format_qty(q)} unités facturées, {format_qty(recu)} enregistrées comme reçues.", refs)
            t.anomalie(
                QTE_SUP_RECEPTION,
                f"{format_qty(manque)} unités et {format_eur(to_minor(manque * prix_f))} HT à justifier. "
                "L’absence de réception dans l’export ne prouve pas l’absence de livraison.",
                refs,
            )

    noms_rec = ", ".join(r["document_id"] for r in t.receptions) or "aucune réception liée"
    resume = f"Facture ↔ {po_id} ↔ {noms_rec}" + (f" ({ecarts} écart(s))" if ecarts else " · lignes concordantes")
    return Etape(F_RAPPROCHEMENT, "ATTENTION" if ecarts else "OK", resume, [ref_po_id])


# ── 04 Contrôles de cohérence ─────────────────────────────────────────────

def controles_coherence(t: _Travail) -> Etape:
    constats = 0
    devise_scope = t.ctx.scope_currency
    ref_dev = t.p(t.inv_id, t.inv, "/currency", "CURRENCY")
    refs_dev = [ref_dev]
    devises_ok = t.inv["currency"] == devise_scope
    if t.commande is not None:
        refs_dev.append(t.p(t.commande["document_id"], t.commande, "/currency", "CURRENCY"))
        devises_ok = devises_ok and t.commande.get("currency") == t.inv["currency"]
    if devises_ok:
        t.check("DEVISE", "PASS", f"Devise {devise_scope} conforme.", refs_dev)
    else:
        constats += 1
        t.check("DEVISE", "FAIL", f"Devise attendue {devise_scope}.", refs_dev)
        t.anomalie(DEVISE_NON_CONFORME, f"Devise de la facture {t.inv['currency']} hors du périmètre {devise_scope} ou différente de la commande.", refs_dev)

    somme = 0
    refs_lignes = []
    lignes_ok = True
    for i, ligne in enumerate(t.inv["lines"]):
        ref_q = t.p(t.inv_id, t.inv, f"/lines/{i}/quantity", t.ligne(i, "QTY"))
        ref_p = t.p(t.inv_id, t.inv, f"/lines/{i}/unit_price_ht", t.ligne(i, "PRICE"))
        ref_m = t.p(t.inv_id, t.inv, f"/lines/{i}/line_amount_ht", t.ligne(i, "AMOUNT"))
        refs_lignes.append(ref_m)
        attendu = to_minor(to_decimal(ligne["quantity"]) * to_decimal(ligne["unit_price_ht"]))
        lu = to_minor(ligne["line_amount_ht"])
        somme += lu
        if attendu != lu:
            lignes_ok = False
            t.anomalie(ERREUR_CALCUL_LIGNE, f"Ligne {i + 1} : {format_eur(lu)} au lieu de {format_eur(attendu)}.", [ref_q, ref_p, ref_m])
    t.check("CALCUL_LIGNES", "PASS" if lignes_ok else "FAIL", "Quantité × prix = montant de ligne." if lignes_ok else "Montant de ligne incohérent.", refs_lignes)
    constats += 0 if lignes_ok else 1

    ref_total = t.p(t.inv_id, t.inv, "/total_ht", "TOTAL")
    total = to_minor(t.inv["total_ht"])
    if somme == total:
        t.check("CALCUL_TOTAL", "PASS", f"Total {format_eur(total)} HT = somme des lignes.", [ref_total] + refs_lignes)
    else:
        constats += 1
        t.check("CALCUL_TOTAL", "FAIL", f"Total {format_eur(total)} HT ≠ somme des lignes {format_eur(somme)} HT.", [ref_total] + refs_lignes)
        t.anomalie(ERREUR_TOTAL, f"Total facture {format_eur(total)} HT, somme des lignes {format_eur(somme)} HT.", [ref_total] + refs_lignes)

    # Doublons : clé fournisseur + numéro normalisé + devise
    cle = cle_metier(t.inv)
    ref_num = t.p(t.inv_id, t.inv, "/invoice_number", "NUMBER")
    candidats = []
    for h in t.ctx.history:
        if cle_metier(h) == cle:
            hid = h["record_id"]
            refs = [ref_num, ref_total,
                    t.p(hid, h, "/normalized_invoice_number" if "normalized_invoice_number" in h else "/invoice_number", "NUMBER"),
                    t.p(hid, h, "/total_ht", "TOTAL"),
                    t.p(hid, h, "/status", "STATUS")]
            candidats.append((hid, h, refs, "historique"))
    for autre in t.ctx.other_invoices:
        if cle_metier(autre) == cle:
            aid = autre["document_id"]
            if aid == t.inv_id:
                # même identifiant de pièce, contenu différent : on distingue les deux sources
                aid = f"{aid}#{empreinte(autre)[:8]}"
            refs = [ref_num, ref_total, t.p(aid, autre, "/invoice_number", "NUMBER"), t.p(aid, autre, "/total_ht", "TOTAL")]
            candidats.append((aid, autre, refs, "facture"))
    if not candidats:
        t.check("DOUBLON", "PASS", f"Aucun autre enregistrement avec la clé {cle[0]} / {cle[1]} / {cle[2]}.", [ref_num])
    else:
        constats += 1
        tous = []
        for cid, doc, refs, nature in candidats:
            tous += refs
            meme_montant = to_minor(doc.get("total_ht", 0)) == total
            statut = f", statut {doc['status']}" if doc.get("status") else ""
            if nature == "historique":
                t.doublon_historique = True
                detail = (f"Même fournisseur {cle[0]}, même numéro normalisé {cle[1]} et même devise que l’enregistrement historique {cid}"
                          f"{statut}{', même montant ' + format_eur(total) + ' HT' if meme_montant else ''}. "
                          "Aucune information de paiement fournie : doublon seulement potentiel.")
            else:
                detail = (f"Même clé {cle[0]} / {cle[1]} / {cle[2]} que la facture reçue {cid}"
                          f"{', même montant ' + format_eur(total) + ' HT' if meme_montant else ''}. Les deux sources sont conservées.")
            t.anomalie(DOUBLON_POTENTIEL, detail, refs)
        t.ajouter_montant("candidate_duplicate_amount", total)
        t.check("DOUBLON", "FAIL", f"{len(candidats)} enregistrement(s) avec la même clé.", tous)

    return Etape(F_COHERENCE, "ATTENTION" if constats else "OK",
                 "Calculs, devise et historique cohérents" if not constats else f"{constats} constat(s) de cohérence", [ref_total])


# ── 05 Analyse des écarts (constat déterministe) ──────────────────────────

def statut_propose(anomalies: list) -> str:
    codes = {a["code"] for a in anomalies}
    if codes & CODES_A_COMPLETER:
        return A_COMPLETER
    if DOUBLON_POTENTIEL in codes:
        return DOUBLON
    if codes:
        return ECART
    return SANS_ECART


def prochaine_action(statut: str, anomalies: list, version: int, doublon_historique: bool) -> str:
    if statut == SANS_ECART:
        return ACTION_SANS_ECART_V1 if version == 1 else ACTION_SANS_ECART_REPRISE
    actions = []
    codes = [a["code"] for a in anomalies]
    if statut == A_COMPLETER:
        codes = [c for c in codes if c in CODES_A_COMPLETER]
    if DOUBLON_POTENTIEL in codes:
        actions.append(ACTION_DOUBLON_HISTORIQUE if doublon_historique else ACTION_DOUBLON_FACTURES)
    for code in codes:
        action = PROCHAINES_ACTIONS.get(code)
        if action and action not in actions:
            actions.append(action)
    return " ".join(actions)


def analyse_ecarts(t: _Travail) -> tuple[Etape, str, str]:
    statut = statut_propose(t.anomalies)
    action = prochaine_action(statut, t.anomalies, t.ctx.analysis_version, t.doublon_historique)
    codes = ", ".join(a["code"] for a in t.anomalies) or "aucune anomalie"
    etat = "OK" if statut == SANS_ECART else "ATTENTION"
    return Etape(F_ANALYSE, etat, f"{LIBELLES_RESULTAT[statut]} ({codes}) · {action}"), statut, action


# ── Enchaînement ──────────────────────────────────────────────────────────

ORDRE = (F_LECTURE, F_REFERENTIEL, F_RAPPROCHEMENT, F_COHERENCE, F_ANALYSE)


def _chrono(fonction, *args):
    debut = time.perf_counter()
    sortie = fonction(*args)
    duree = (time.perf_counter() - debut) * 1000
    etape = sortie[0] if isinstance(sortie, tuple) else sortie
    etape.duree_ms = round(duree, 3)
    return sortie


def controler(ctx: Contexte) -> Controle:
    """Exécute les quatre fonctions de contrôle puis l'analyse déterministe des écarts."""
    t = _Travail(ctx)
    etapes: list[Etape] = []
    try:
        etapes.append(_chrono(lecture_qualification, t))
        etapes.append(_chrono(referentiel_fournisseur, t))
        etapes.append(_chrono(rapprochement_achats, t))
        etapes.append(_chrono(controles_coherence, t))
        etape, statut, action = _chrono(analyse_ecarts, t)
        etapes.append(etape)
    except DonneeInvalide as exc:
        fait = {e.function_id for e in etapes}
        bloquee = next(f for f in ORDRE if f not in fait)
        etapes.append(Etape(bloquee, "BLOQUE", f"Contrôle bloqué : {exc}"))
        for f in ORDRE:
            if f not in fait and f != bloquee:
                etapes.append(Etape(f, "NON_EXECUTEE", "Non exécutée : étape précédente bloquée"))
        utilisees = dict(t.utilisees)
        utilisees.setdefault(t.inv_id, ctx.invoice)
        return Controle(None, etapes, True, str(exc), utilisees, _empreinte_entrees(utilisees))

    result = {
        "invoice_document_id": t.inv_id,
        "proposed_status": statut,
        "checks": t.checks,
        "anomalies": t.anomalies,
        "evidence": t.preuves.items,
        "next_action": action,
        "human_decision_required": True,
        "calculated_amounts_ht_minor": dict(t.montants),
        "currency": "EUR",
    }
    if t.quantites:
        result["calculated_quantities"] = {k: _nombre_json(v) for k, v in t.quantites.items()}
    return Controle(result, etapes, False, None, dict(t.utilisees), _empreinte_entrees(t.utilisees))


def _nombre_json(d: Decimal):
    return int(d) if d == d.to_integral_value() else float(d)


def _empreinte_entrees(utilisees: dict) -> str:
    return empreinte({"rules_version": RULES_VERSION, "sources": {k: empreinte(v) for k, v in sorted(utilisees.items())}})


def contexte_depuis_jeu(jeu: dict, document_id: str, associations=None, version: int = 1, extra=None) -> Contexte:
    """Construit un contexte à partir du fichier entrees.json (tests et contrôle sans base)."""
    extra = extra or {}
    factures = {f["document_id"]: f for f in jeu["invoices"]}
    pos = {p["document_id"]: p for p in jeu["purchase_orders"] + extra.get("purchase_orders", [])}
    recs = list(jeu["goods_receipts"]) + list(extra.get("goods_receipts", []))
    inv = factures[document_id]
    return Contexte(
        invoice=inv,
        suppliers={s["supplier_id"]: s for s in jeu["suppliers"]},
        purchase_orders=pos,
        receipts=recs,
        history=list(jeu.get("processing_history", [])),
        search_scope=jeu.get("search_scope"),
        associations=list(associations or []),
        other_invoices=[f for k, f in factures.items() if k != document_id],
        rules=jeu.get("rules", {}),
        analysis_version=version,
        scope_currency=jeu.get("scope", {}).get("currency", "EUR"),
    )
