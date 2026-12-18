"""Validateurs des contrats de sortie, sans dépendance.

- `valider_resultat` : résultat de contrôle (schemas/resultat-controle.schema.json)
  + vérification que chaque preuve se résout réellement dans sa source.
- `valider_note` : note d'analyse (schemas/reponse-agent.schema.json), qu'elle vienne
  des règles ou de Pi, + références, montants, quantités et devise vérifiés.
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

from .money import to_decimal
from .rules import A_COMPLETER, CODES_A_COMPLETER, SANS_ECART, resoudre_pointeur

STATUTS = {"RAPPROCHE_SANS_ECART_DETECTE", "ECART_A_EXAMINER", "DOUBLON_POTENTIEL_A_EXAMINER", "A_COMPLETER"}
CHAMPS_REQUIS = ["invoice_document_id", "proposed_status", "checks", "anomalies", "evidence", "next_action", "human_decision_required"]
CHAMPS_OPTIONNELS = ["calculated_amounts_ht_minor", "calculated_quantities", "currency", "analysis_metadata"]
META_REQUIS = ["case_id", "analysis_id", "analysis_version", "rules_version", "input_hash", "created_at", "control_mode"]


def _texte(v) -> bool:
    return isinstance(v, str) and len(v) > 0


def _entier(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _nombre(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _egal(a, b) -> bool:
    if _nombre(a) and _nombre(b):
        return to_decimal(a) == to_decimal(b)
    return a == b and type(a) is type(b)


def _refs(liste, chemin, erreurs, min_un=False):
    if not isinstance(liste, list) or not all(isinstance(x, str) for x in liste):
        erreurs.append(f"{chemin} : liste de références attendue")
        return []
    if len(set(liste)) != len(liste):
        erreurs.append(f"{chemin} : références en double")
    if min_un and not liste:
        erreurs.append(f"{chemin} : au moins une preuve attendue")
    return liste


def valider_resultat(result, sources: dict) -> list[str]:
    """Renvoie la liste des erreurs. `sources` : source_id -> contenu, pour résoudre les preuves."""
    e: list[str] = []
    if not isinstance(result, dict):
        return ["résultat : objet attendu"]
    for c in CHAMPS_REQUIS:
        if c not in result:
            e.append(f"champ requis manquant : {c}")
    for c in result:
        if c not in CHAMPS_REQUIS and c not in CHAMPS_OPTIONNELS:
            e.append(f"champ non autorisé : {c}")
    if e:
        return e

    if not _texte(result["invoice_document_id"]):
        e.append("invoice_document_id vide")
    if result["proposed_status"] not in STATUTS:
        e.append(f"proposed_status inconnu : {result['proposed_status']!r}")
    if not _texte(result["next_action"]):
        e.append("next_action vide")
    if result["human_decision_required"] is not True:
        e.append("human_decision_required doit valoir true")

    # Preuves
    ids = set()
    if not isinstance(result["evidence"], list) or not result["evidence"]:
        e.append("evidence : au moins une preuve attendue")
    else:
        for i, p in enumerate(result["evidence"]):
            ch = f"evidence[{i}]"
            if not isinstance(p, dict) or set(p) != {"evidence_id", "source_id", "field_path", "observed_value"}:
                e.append(f"{ch} : champs attendus evidence_id, source_id, field_path, observed_value")
                continue
            if not _texte(p["evidence_id"]) or not _texte(p["source_id"]) or not isinstance(p["field_path"], str):
                e.append(f"{ch} : identifiants invalides")
                continue
            if p["evidence_id"] in ids:
                e.append(f"{ch} : evidence_id en double {p['evidence_id']}")
            ids.add(p["evidence_id"])
            if p["source_id"] not in sources:
                e.append(f"{ch} : source inconnue {p['source_id']}")
                continue
            try:
                valeur = resoudre_pointeur(sources[p["source_id"]], p["field_path"])
            except KeyError:
                e.append(f"{ch} : chemin introuvable {p['source_id']}{p['field_path']}")
                continue
            if not _egal(valeur, p["observed_value"]):
                e.append(f"{ch} : valeur {p['observed_value']!r} ≠ source {valeur!r}")

    # Contrôles et anomalies
    if not isinstance(result["checks"], list) or not result["checks"]:
        e.append("checks : au moins un contrôle attendu")
    else:
        for i, c in enumerate(result["checks"]):
            ch = f"checks[{i}]"
            if not isinstance(c, dict) or set(c) != {"check_id", "status", "detail", "evidence_refs"}:
                e.append(f"{ch} : champs attendus check_id, status, detail, evidence_refs")
                continue
            if not _texte(c["check_id"]) or not _texte(c["detail"]):
                e.append(f"{ch} : check_id ou detail vide")
            if c["status"] not in ("PASS", "FAIL", "NOT_EVALUATED"):
                e.append(f"{ch} : status inconnu")
            for r in _refs(c["evidence_refs"], f"{ch}.evidence_refs", e):
                if r not in ids:
                    e.append(f"{ch} : référence inexistante {r}")
    if not isinstance(result["anomalies"], list):
        e.append("anomalies : liste attendue")
    else:
        for i, a in enumerate(result["anomalies"]):
            ch = f"anomalies[{i}]"
            if not isinstance(a, dict) or set(a) != {"code", "detail", "evidence_refs"}:
                e.append(f"{ch} : champs attendus code, detail, evidence_refs")
                continue
            if not _texte(a["code"]) or not _texte(a["detail"]):
                e.append(f"{ch} : code ou detail vide")
            for r in _refs(a["evidence_refs"], f"{ch}.evidence_refs", e, min_un=True):
                if r not in ids:
                    e.append(f"{ch} : référence inexistante {r}")

    # Cohérence statut / anomalies
    if isinstance(result["anomalies"], list):
        codes = {a.get("code") for a in result["anomalies"] if isinstance(a, dict)}
        statut = result["proposed_status"]
        if statut == SANS_ECART and codes:
            e.append("statut sans écart alors que des anomalies existent")
        if statut != SANS_ECART and statut in STATUTS and not codes:
            e.append("statut d'écart sans anomalie justificative")
        if statut == A_COMPLETER and not (codes & CODES_A_COMPLETER):
            e.append("statut à compléter sans anomalie de complétude")

    # Optionnels
    montants = result.get("calculated_amounts_ht_minor", {})
    if not isinstance(montants, dict) or not all(_entier(v) for v in montants.values()):
        e.append("calculated_amounts_ht_minor : entiers (centimes) attendus")
    qtes = result.get("calculated_quantities", {})
    if not isinstance(qtes, dict) or not all(_nombre(v) for v in qtes.values()):
        e.append("calculated_quantities : nombres attendus")
    if "currency" in result and result["currency"] != "EUR":
        e.append("currency doit valoir EUR")
    meta = result.get("analysis_metadata")
    if meta is not None:
        if not isinstance(meta, dict) or set(meta) != set(META_REQUIS):
            e.append("analysis_metadata : champs attendus " + ", ".join(META_REQUIS))
        else:
            if meta["control_mode"] != "DETERMINISTIC_RULES":
                e.append("analysis_metadata.control_mode doit valoir DETERMINISTIC_RULES")
            if not _entier(meta["analysis_version"]) or meta["analysis_version"] < 1:
                e.append("analysis_metadata.analysis_version invalide")
    return e


# ── Notes d'analyse (règles ou Pi) ────────────────────────────────────────

CHAMPS_NOTE_REQUIS = ["invoice_document_id", "explanation", "proposed_next_action", "evidence_refs", "limitations"]
CHAMPS_NOTE = set(CHAMPS_NOTE_REQUIS) | {"draft_request"}

# Un nombre commence après un caractère qui n'est ni un chiffre ni un séparateur. Les milliers sont groupés
# par trois après une espace ou un point. Une virgule suivie d'une espace sépare deux éléments d'une
# énumération (« F004, 1 800,00 € ») et ne fait jamais partie d'un nombre.
_RE_MONTANT = re.compile(r"(?<![\d,.])(\d{1,3}(?:[\s  .]\d{3})+(?:,\d{1,2})?|\d+(?:[.,]\d{1,2})?)\s*(?:€|EUR\b|euros?\b)",
                         re.IGNORECASE)
_RE_QUANTITE = re.compile(r"(?<![\d,.])(\d{1,3}(?:[\s  ]\d{3})+|\d+)\s*(?:unités?\b|u\.)", re.IGNORECASE)
_RE_AUTRE_DEVISE = re.compile(r"\$|£|¥|\b(?:USD|GBP|CHF|JPY|CAD|AUD|dollars?|livres sterling)\b", re.IGNORECASE)
_RE_PAIEMENT = re.compile(
    r"\b(?:peu(?:t|vent)|doi(?:t|vent)|pourra(?:it)?)\s+être\s+(?:payée?s?|réglée?s?|mise?s? en paiement)\b"
    r"|\bautoris\w*\s+(?:le\s+|au\s+)?paiement\b|\bvalider\s+le\s+paiement\b|\bbon\s+pour\s+paiement\b",
    re.IGNORECASE,
)


def _lire_nombre(brut: str) -> Decimal | None:
    s = re.sub(r"[\s  ]", "", brut)
    if "," in s and "." in s:
        dec = "," if s.rfind(",") > s.rfind(".") else "."
        s = s.replace("." if dec == "," else ",", "").replace(",", ".")
    elif "," in s:
        s = s.replace(",", ".") if re.fullmatch(r"\d+,\d{1,2}", s) else s.replace(",", "")
    elif "." in s and not re.fullmatch(r"\d+\.\d{1,2}", s):
        s = s.replace(".", "")
    try:
        return Decimal(s)
    except InvalidOperation:
        return None


def _valeurs_autorisees(result: dict) -> tuple[set, set]:
    montants, quantites = set(), set()
    for minor in (result.get("calculated_amounts_ht_minor") or {}).values():
        montants.add(Decimal(minor) / 100)
    for q in (result.get("calculated_quantities") or {}).values():
        quantites.add(to_decimal(q))
    for p in result.get("evidence", []):
        v = p.get("observed_value")
        if _nombre(v):
            d = to_decimal(v)
            chemin = p.get("field_path", "")
            if "quantity" in chemin:
                quantites.add(d)
            else:
                montants.add(d)
    return montants, quantites


def verifier_chiffres(textes: list[str], result: dict) -> list[str]:
    """Montants, quantités et devises cités doivent correspondre aux résultats déterministes."""
    erreurs = []
    montants, quantites = _valeurs_autorisees(result)
    for texte in textes:
        if not texte:
            continue
        if _RE_AUTRE_DEVISE.search(texte):
            erreurs.append("devise autre que EUR citée")
        if _RE_PAIEMENT.search(texte):
            erreurs.append("la note ne peut pas autoriser un paiement")
        for m in _RE_MONTANT.finditer(texte):
            n = _lire_nombre(m.group(1))
            if n is None or n not in montants:
                erreurs.append(f"montant cité non conforme aux calculs : {m.group(0).strip()}")
        for m in _RE_QUANTITE.finditer(texte):
            n = _lire_nombre(m.group(1))
            if n is None or n not in quantites:
                erreurs.append(f"quantité citée non conforme aux calculs : {m.group(0).strip()}")
    return erreurs


def valider_note(note, result: dict) -> list[str]:
    e: list[str] = []
    if not isinstance(note, dict):
        return ["note : objet JSON attendu"]
    for c in CHAMPS_NOTE_REQUIS:
        if c not in note:
            e.append(f"champ requis manquant : {c}")
    for c in note:
        if c not in CHAMPS_NOTE:
            e.append(f"champ non autorisé : {c}")
    if e:
        return e
    if note["invoice_document_id"] != result.get("invoice_document_id"):
        e.append("invoice_document_id différent du dossier")
    if not isinstance(note["explanation"], str) or not 10 <= len(note["explanation"]) <= 1200:
        e.append("explanation : texte de 10 à 1200 caractères attendu")
    if not isinstance(note["proposed_next_action"], str) or not 5 <= len(note["proposed_next_action"]) <= 400:
        e.append("proposed_next_action : texte de 5 à 400 caractères attendu")
    refs = note["evidence_refs"]
    if not isinstance(refs, list) or not refs or not all(isinstance(r, str) and r for r in refs) or len(set(refs)) != len(refs):
        e.append("evidence_refs : liste non vide de références uniques attendue")
    else:
        connues = {p["evidence_id"] for p in result.get("evidence", [])}
        for r in refs:
            if r not in connues:
                e.append(f"référence de preuve inexistante : {r}")
    lim = note["limitations"]
    if not isinstance(lim, list) or len(lim) > 4 or not all(isinstance(x, str) and len(x) <= 300 for x in lim):
        e.append("limitations : au plus 4 textes de 300 caractères")
    if "draft_request" in note and (not isinstance(note["draft_request"], str) or len(note["draft_request"]) > 1000):
        e.append("draft_request : texte de 1000 caractères au plus")
    if not e:
        e += verifier_chiffres([note["explanation"], note["proposed_next_action"], note.get("draft_request", ""), *lim], result)
    return e
