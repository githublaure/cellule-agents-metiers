"""Parcours de démonstration complet, cliqué dans un vrai navigateur (Playwright + Chrome).

Facultatif : nécessite `pip install playwright` et un Chrome installé. Pas lancé par
`python -m unittest`. Usage :
    python3 app.py --no-browser --port 8799 --db /tmp/demo.sqlite   # dans un autre terminal
    python3 tests/e2e_navigateur.py http://127.0.0.1:8799 captures/ [chemin-vers-un-faux-pi]
"""

import json
import sys
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8799"
CAPTURES = Path(sys.argv[2] if len(sys.argv) > 2 else "captures")
FAUX_PI = sys.argv[3] if len(sys.argv) > 3 else None
CAPTURES.mkdir(parents=True, exist_ok=True)
erreurs_console = []
etapes = []


def ok(message):
    etapes.append(message)
    print("✓", message)


def main():
    with sync_playwright() as p:
        nav = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
        page = nav.new_page(viewport={"width": 1440, "height": 1000}, locale="fr-FR", timezone_id="Europe/Paris")
        page.on("pageerror", lambda e: erreurs_console.append(str(e)))
        page.on("console", lambda m: erreurs_console.append(m.text) if m.type == "error" else None)
        kpis = page.locator("#kpis")

        def capture(nom, pleine=True):
            page.screenshot(path=str(CAPTURES / f"{nom}.png"), full_page=pleine)

        def cliquer(texte):
            page.get_by_role("button", name=texte, exact=True).first.click()

        page.goto(BASE)
        expect(page.get_by_role("heading", name="Cellule d’agents métiers")).to_be_visible()
        capture("01-accueil-vide")
        ok("page ouverte, base vide")

        # 0 à 45 s : charger puis contrôler
        cliquer("Charger le jeu")
        expect(page.locator(".toast").last).to_contain_text("6 dossier(s) créé(s)")
        cliquer("Lancer les contrôles")
        expect(page.locator(".toast").last).to_contain_text("6 analyse(s)")
        expect(kpis).to_contain_text("10 850,00")
        expect(kpis.locator(".kpi").nth(2)).to_contain_text("2")
        expect(kpis.locator(".kpi").nth(3)).to_contain_text("4")
        expect(page.locator(".fonction")).to_have_count(7)
        expect(page.locator(".fonction").first).to_contain_text("Terminé")
        capture("02-vue-cellule")
        ok("lot contrôlé : 6 dossiers, 10 850,00 € HT, 2 sans écart, 4 à examiner ou compléter ; 7 cartes alimentées")

        # 45 à 150 s : résultats puis F002
        page.get_by_role("tab", name="Dossiers").click()
        expect(page.locator("tbody tr[data-dossier]")).to_have_count(6)
        capture("03-dossiers", pleine=False)
        page.locator("tr[data-dossier='DOS-F002']").click()
        detail = page.locator("#detail")
        expect(detail).to_contain_text("PRIX_UNITAIRE_SUPERIEUR_COMMANDE")
        expect(detail).to_contain_text("200,00")
        expect(detail).to_contain_text("F002_PRICE")
        cliquer("Expliquer cet écart")
        expect(detail.locator(".note-carte.regles")).to_contain_text("écart de prix de 200,00 € HT")
        ok("F002 : écart de 200,00 € HT, preuves F002/PO-002/REC-002, explication par règles")

        # 150 à 195 s : demande de justificatif F002 puis F004
        detail.locator("input[name=auteur]").last.fill("Laure")
        detail.locator("textarea[name=commentaire]").fill("Justificatif du prix demandé aux Achats")
        cliquer("Enregistrer la demande")
        expect(detail.locator(".historique-revue")).to_contain_text("Laure")
        expect(detail.locator(".historique-revue")).to_contain_text("aucun message envoyé")
        expect(detail).to_contain_text("En attente de complément")
        capture("04-f002-explication-et-demande")
        ok("décision humaine horodatée sur F002, brouillon non envoyé")
        page.locator("tr[data-dossier='DOS-F004']").click()
        expect(detail).to_contain_text("doublon seulement potentiel")
        expect(detail).not_to_contain_text("déjà payé")
        capture("05-f004-doublon-potentiel")
        ok("F004 : doublon seulement potentiel, aucune affirmation de paiement")

        # 195 à 255 s : F005
        cliquer("Ajouter les pièces F005")
        expect(detail).to_contain_text("confirmation humaine requise")
        expect(detail).to_contain_text("À compléter")
        detail.locator("form[data-form=confirmer] input[name=auteur]").fill("Laure")
        cliquer("Confirmer l’association")
        expect(detail).to_contain_text("Confirmée")
        cliquer("Reprendre le dossier")
        expect(detail.get_by_role("button", name="v2 (actuelle)")).to_be_visible()
        expect(detail).to_contain_text("Rapproché sans écart détecté")
        capture("06-f005-version-2")
        detail.get_by_role("button", name="v1", exact=True).click()
        expect(detail).to_contain_text("Version 1 conservée")
        expect(detail).to_contain_text("COMMANDE_NON_RETROUVEE_DANS_EXPORT")
        capture("07-f005-version-1-conservee")
        ok("F005 : association confirmée, reprise en v2 sans écart, v1 « À compléter » consultable")

        # 255 à 300 s : réimport F001, rechargement, export
        cliquer("Réimporter F001")
        expect(page.locator(".toast").last).to_contain_text("aucun dossier ni décision en double")
        page.reload()
        expect(kpis).to_contain_text("10 850,00")
        expect(kpis.locator(".kpi").first).to_contain_text("6")
        expect(kpis.locator(".kpi").nth(2)).to_contain_text("3")
        expect(kpis.locator(".kpi").nth(3)).to_contain_text("3")
        ok("réimport F001 sans doublon ; après rechargement : 6 dossiers, 3 sans écart, 3 à examiner")
        export = page.request.get(f"{BASE}/api/export/lot").json()
        assert export["compteurs"]["dossiers"] == 6 and export["compteurs"]["sans_ecart"] == 3
        f5 = next(d for d in export["dossiers"] if d["case"]["case_id"] == "DOS-F005")
        assert [a["version"] for a in f5["analyses"]] == [2, 1]
        ok("export JSON du lot relisible : versions, sources, événements et modes")
        page.get_by_role("tab", name="Journal").click()
        expect(page.locator("table.journal")).to_contain_text("Réimport rattaché")
        capture("08-journal", pleine=False)
        page.get_by_role("tab", name="Le bureau").click()
        expect(page.locator("#bureau-toile")).to_be_visible()
        expect(page.locator("#bureau-etat")).to_contain_text("à jour", timeout=15000)
        page.get_by_role("button", name="Rejouer le dernier lot").click()
        page.locator('[data-vitesse="4"]').click()
        page.wait_for_timeout(3000)
        expect(page.locator("#bureau-etat")).to_contain_text("Relecture")
        expect(page.locator("#bureau-legende")).to_contain_text("DOS-F00")
        capture("08b-bureau", pleine=False)
        ok("le bureau rejoue le dernier lot à partir du journal")
        page.get_by_role("tab", name="Vue cellule").click()
        capture("09-vue-cellule-fin")

        if FAUX_PI:
            page.get_by_role("button", name="Mode Pi réel").click()
            expect(page.locator("#pi-panneau")).to_be_visible()
            page.locator("#form-pi input[name=binaire]").fill(FAUX_PI)
            page.locator("#form-pi input[name=modele]").fill("fake-model-1")
            page.get_by_role("button", name="Vérifier Pi").click()
            expect(page.locator(".toast").last).to_contain_text("Pi trouvé")
            page.get_by_role("tab", name="Dossiers").click()
            page.locator("tr[data-dossier='DOS-F002']").click()
            page.get_by_role("button", name="Expliquer cet écart avec Pi").click()
            expect(page.locator("#detail .note-carte.pi").first).to_contain_text("Note Pi · aide à relire", timeout=15000)
            expect(page.locator("#detail .note-carte.pi").first).to_contain_text("fake-model-1")
            capture("10-mode-pi-faux-pi")
            ok("mode Pi (fausse commande) : appel en arrière-plan, note validée affichée à part avec modèle et durée")
            page.get_by_role("button", name="Mode démonstration déterministe").click()

        nav.close()
    print(json.dumps({"etapes": etapes, "erreurs_console": erreurs_console}, ensure_ascii=False, indent=1))
    if erreurs_console:
        sys.exit(1)


if __name__ == "__main__":
    main()
