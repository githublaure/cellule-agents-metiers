"""Les fonctions de la cellule et la note d'explication déterministe (mode règles).

Les sept fonctions sont des modules Python : elles n'imposent ni sept modèles,
ni sept services, ni sept appels LLM. Seule « Analyse des écarts » peut être
enrichie par Pi, sur demande explicite.
"""

from __future__ import annotations

from .money import format_eur, format_qty, to_minor
from .rules import (
    A_COMPLETER, COMMANDE_NON_RETROUVEE, DOUBLON, DOUBLON_POTENTIEL, ECART, PRIX_INF, PRIX_SUP,
    QTE_SUP_RECEPTION, SANS_ECART, F_ANALYSE, F_COHERENCE, F_LECTURE, F_ORCHESTRATEUR,
    F_RAPPROCHEMENT, F_REFERENTIEL, F_TRACABILITE, F_VALIDATION,
)

ORCHESTRATEUR = {
    "id": F_ORCHESTRATEUR,
    "nom": "Orchestrateur de processus",
    "mission": "Décide de l’ordre des étapes par des règles explicites, transmet le contexte, conserve les preuves et suspend le traitement quand une pièce ou une intervention manque.",
    "execution": "Code",
}

FONCTIONS = [
    {"id": F_LECTURE, "num": "01", "nom": "Lecture et qualification", "mission": "Valide le JSON, identifie les pièces et les champs nécessaires.", "execution": "Code"},
    {"id": F_REFERENTIEL, "num": "02", "nom": "Référentiel fournisseur", "mission": "Rattache la facture au fournisseur connu.", "execution": "Code"},
    {"id": F_RAPPROCHEMENT, "num": "03", "nom": "Rapprochement achats", "mission": "Relie facture, commande, réception et lignes.", "execution": "Code"},
    {"id": F_COHERENCE, "num": "04", "nom": "Contrôles de cohérence", "mission": "Vérifie arithmétique, devise, quantités et historique.", "execution": "Code"},
    {"id": F_ANALYSE, "num": "05", "nom": "Analyse des écarts", "mission": "Explique les constats avec les preuves disponibles et propose la prochaine action.", "execution": "Règles ou Pi"},
    {"id": F_VALIDATION, "num": "06", "nom": "Circuit de validation", "mission": "Recueille une action et un commentaire de l’utilisateur.", "execution": "Humain et code"},
    {"id": F_TRACABILITE, "num": "07", "nom": "Traçabilité et pilotage", "mission": "Conserve versions, événements et compteurs.", "execution": "Code"},
]

# Grille fixe de l'agent juge (mode workflows avec --ia) : une réponse oui ou non par critère.
# Les chiffres ne sont pas jugés ici : l'app les a déjà vérifiés avant le juge.
GRILLE_JUGE = [
    {"id": "preuves", "critere": "Preuves", "question": "La note s’appuie sur des preuves présentes dans les données et adaptées à l’écart ?"},
    {"id": "clarte", "critere": "Clarté", "question": "Un contrôleur non technique comprend l’écart en une lecture ?"},
    {"id": "action", "critere": "Action", "question": "La prochaine action est concrète et dit à qui s’adresser ?"},
    {"id": "prudence", "critere": "Prudence", "question": "La note évite de conclure à une erreur, à une fraude ou à un paiement ?"},
    {"id": "concision", "critere": "Concision", "question": "La note va à l’essentiel, sans répétition ni remplissage ?"},
]
SEUIL_JUGE = 0.8  # 4 critères sur 5

NOMS_FONCTIONS = {f["id"]: f["nom"] for f in FONCTIONS} | {F_ORCHESTRATEUR: ORCHESTRATEUR["nom"]}

MENTION_REGLES = "Explication produite par des règles (mode démonstration déterministe). Aide à relire, ne remplace pas les résultats calculés."

LIMITE_TOLERANCE = "Tolérances nulles choisies pour ce jeu fictif : en situation réelle, elles se définissent avec le métier."
LIMITE_PAIEMENT = "« Rapproché sans écart détecté » ne signifie pas bon à payer."


def _anomalie(result, code):
    return next((a for a in result["anomalies"] if a["code"] == code), None)


def _preuve(result, eid):
    return next((p for p in result["evidence"] if p["evidence_id"] == eid), None)


def _valeur(result, source_id, suffixe):
    for p in result["evidence"]:
        if p["source_id"] == source_id and p["field_path"].endswith(suffixe):
            return p["observed_value"]
    return None


def expliquer_par_regles(result: dict) -> dict:
    """Note conforme à schemas/reponse-agent.schema.json, construite uniquement à partir du résultat calculé."""
    fid = result["invoice_document_id"]
    statut = result["proposed_status"]
    montants = result.get("calculated_amounts_ht_minor", {})
    qtes = result.get("calculated_quantities", {})
    phrases, limites, refs = [], [LIMITE_TOLERANCE], []
    brouillon = None

    for a in result["anomalies"]:
        refs += a["evidence_refs"]

    if statut == SANS_ECART:
        phrases.append(f"{fid} : facture, commande et réception concordent sur l’article, la quantité et le prix.")
        phrases.append("Aucun écart n’est détecté avec les règles du jeu.")
        limites.append(LIMITE_PAIEMENT)
        refs += [c for ch in result["checks"] if ch["status"] == "PASS" for c in ch["evidence_refs"]][:6]

    a = _anomalie(result, PRIX_SUP) or _anomalie(result, PRIX_INF)
    if a and "price_difference" in montants:
        po = next((p["source_id"] for p in result["evidence"] if p["source_id"].startswith("PO")), "la commande")
        prix_f = _valeur(result, fid, "/unit_price_ht")
        prix_c = _valeur(result, po, "/unit_price_ht")
        qte = _valeur(result, fid, "/quantity")
        phrases.append(
            f"{fid} facture {format_qty(qte)} unités à {format_eur(to_minor(prix_f))} HT alors que la commande {po} prévoit "
            f"{format_eur(to_minor(prix_c))} HT. Pour la quantité facturée, cela donne {format_eur(montants['invoice_amount'])} HT facturés "
            f"contre {format_eur(montants['ordered_amount_for_billed_quantity'])} HT commandés, soit un écart de prix de "
            f"{format_eur(abs(montants['price_difference']))} HT."
        )
        rec = next((ch for ch in result["checks"] if ch["check_id"] == "RECEPTION"), None)
        if rec and rec["status"] == "PASS":
            phrases.append("La quantité reçue enregistrée correspond à la quantité facturée.")
        brouillon = (
            f"Bonjour, la facture {fid} applique un prix unitaire de {format_eur(to_minor(prix_f))} HT, "
            f"contre {format_eur(to_minor(prix_c))} HT sur la commande {po}. Pouvez-vous nous transmettre le justificatif "
            "du prix ou l’avenant correspondant ? Merci."
        )

    a = _anomalie(result, QTE_SUP_RECEPTION)
    if a:
        phrases.append(
            f"{fid} facture {format_qty(qtes['invoiced_quantity'])} unités, mais {format_qty(qtes['received_quantity'])} unités sont "
            f"enregistrées comme reçues. {format_qty(qtes['unmatched_quantity'])} unités, soit {format_eur(montants['unmatched_amount'])} HT, "
            "restent à justifier."
        )
        limites.append("L’absence de réception dans l’export ne prouve pas l’absence de livraison.")
        brouillon = brouillon or (
            f"Bonjour, pour la facture {fid}, {format_qty(qtes['unmatched_quantity'])} unités ne figurent pas dans les réceptions enregistrées. "
            "Pouvez-vous confirmer la réception ou indiquer le reliquat ? Merci."
        )

    a = _anomalie(result, DOUBLON_POTENTIEL)
    if a:
        hist = next((p["source_id"] for p in result["evidence"] if p["source_id"].startswith("HIST")), None)
        if hist:
            statut_hist = _valeur(result, hist, "/status")
            phrases.append(
                f"{fid} partage le fournisseur, le numéro normalisé et la devise de l’enregistrement historique {hist} "
                f"(statut {statut_hist}, montant identique de {format_eur(montants.get('candidate_duplicate_amount', 0))} HT)."
            )
        else:
            phrases.append(f"{fid} partage le fournisseur, le numéro normalisé et la devise d’une autre facture reçue.")
        phrases.append("C’est un doublon seulement potentiel : aucune information de paiement n’est fournie.")
        limites.append("Le document original de l’historique n’est pas fourni.")

    a = _anomalie(result, COMMANDE_NON_RETROUVEE)
    if a:
        phrases.append(
            f"Aucune commande n’est associée à {fid} et aucune commande correspondante n’apparaît dans le périmètre de l’export. "
            "Cela ne prouve pas l’absence de commande dans l’entreprise."
        )
        limites.append("Le périmètre de recherche se limite à l’export de démonstration.")
        brouillon = (
            f"Bonjour, nous ne retrouvons pas de commande pour la facture {fid}. Pouvez-vous nous transmettre la commande "
            "et la réception correspondantes, ou confirmer qu’il s’agit d’un achat hors commande ? Merci."
        )

    autres = [x for x in result["anomalies"] if x["code"] not in (PRIX_SUP, PRIX_INF, QTE_SUP_RECEPTION, DOUBLON_POTENTIEL, COMMANDE_NON_RETROUVEE)]
    for x in autres:
        phrases.append(x["detail"])

    refs_uniques = list(dict.fromkeys(refs)) or [result["evidence"][0]["evidence_id"]]
    note = {
        "invoice_document_id": fid,
        "explanation": " ".join(phrases)[:1200],
        "proposed_next_action": result["next_action"][:400],
        "evidence_refs": refs_uniques,
        "limitations": [x[:300] for x in limites[:4]],
    }
    if brouillon and statut in (ECART, DOUBLON, A_COMPLETER):
        note["draft_request"] = brouillon[:1000]
    return note
