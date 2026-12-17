// Onglet « Le bureau » : chaque événement du journal devient un geste (web/bureau.js, partie sans dessin).
//   node tests/test_bureau.mjs                 exemples écrits à la main
//   node tests/test_bureau.mjs journal.json    en plus, un vrai journal produit par tests/test_bureau.py
import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { createRequire } from "node:module"

const B = createRequire(import.meta.url)("../web/bureau.js")
const STYLES = new Set(["neutre", "ok", "alerte", "erreur", "humain", "pi"])
const evt = (champs) => ({ case_id: null, actor: "code", status: "OK", detail: "", ...champs })
let n = 0
const cas = (nom, fn) => { fn(); n++; console.log("✓", nom) }

cas("chaque événement a son personnage", () => {
	assert.equal(B.qui(evt({ function_id: "referentiel" })), "f02")
	assert.equal(B.qui(evt({ function_id: "analyse", actor: "pi" })), "f05")
	assert.equal(B.qui(evt({ function_id: "analyse", actor: "juge" })), "juge")
	assert.equal(B.qui(evt({ function_id: "validation", actor: "humain:Contrôleur" })), "humain")
	assert.equal(B.qui(evt({ function_id: "orchestrateur" })), "orch")
	assert.equal(B.qui(evt({ function_id: "inconnue" })), "orch")
})

cas("les bulles disent l’étape en quelques mots", () => {
	const b = (champs) => B.bulle(evt(champs))
	assert.deepEqual(b({ function_id: "referentiel", action: "Référentiel fournisseur", detail: "Rattaché à S02 · Fournisseur fictif 2" }),
		{ texte: "fournisseur S02 ✓", style: "ok" })
	assert.deepEqual(b({ function_id: "rapprochement", action: "Rapprochement achats", status: "ATTENTION",
		detail: "Commande non retrouvée dans l’export : dossier à compléter" }), { texte: "commande introuvable !", style: "alerte" })
	assert.equal(b({ function_id: "analyse", action: "Analyse des écarts", status: "ATTENTION",
		detail: "Doublon potentiel à examiner (DOUBLON_POTENTIEL) · Examiner les deux enregistrements" }).texte, "doublon potentiel à examiner")
	assert.deepEqual(b({ function_id: "analyse", actor: "juge", action: "Note jugée", status: "ATTENTION",
		detail: "Juge : 3/5 critères au tour 1 · à revoir : Clarté, Concision." }), { texte: "3/5 · à réécrire", style: "alerte" })
	assert.equal(b({ function_id: "analyse", actor: "juge", action: "Note jugée", detail: "Juge : 5/5 critères au tour 2." }).texte, "5/5 ✓ note retenue")
	assert.deepEqual(b({ function_id: "validation", actor: "humain:Contrôleur", action: "Décision humaine",
		detail: "Accepter l’écart avec justification : « réception partielle »." }), { texte: "écart accepté", style: "humain" })
	assert.equal(b({ function_id: "orchestrateur", action: "Lot reçu", detail: "entrees.json : 6 facture(s) présentée(s), 25 nouvelle(s) pièce(s)" }).texte,
		"lot reçu · 6 factures")
	assert.equal(b({ function_id: "analyse", actor: "pi", action: "Appel Pi lancé", status: "EN_COURS" }).style, "pi")
})

cas("on voit qui agit : code, Pi ou humain", () => {
	assert.equal(B.agit(evt({ function_id: "analyse", actor: "pi", mode: "PI" })), "pi")
	assert.equal(B.agit(evt({ function_id: "analyse", actor: "juge", mode: "PI" })), "pi")
	assert.equal(B.agit(evt({ function_id: "validation", actor: "humain:Laure", mode: "HUMAIN" })), "humain")
	assert.equal(B.agit(evt({ function_id: "rapprochement", mode: "DETERMINISTE" })), "code")
	assert.equal(B.geste(evt({ function_id: "analyse", actor: "pi", mode: "PI", action: "Appel Pi lancé" })).bulle.agit, "pi")
})

cas("on voit qui pilote : run workflows, page web ou terminal", () => {
	const p = (source) => B.pilote(evt({ source }))
	assert.deepEqual(p("workflows controler"), { par: "workflows", etape: "sh", texte: "sh · python3 cellule_cli.py controler" })
	assert.equal(p("workflows note-ia").etape, "agent")
	assert.match(p("workflows note-ia").texte, /session harness/)      // Pi travaille dans une session du host harness
	assert.equal(p("workflows jugement").etape, "agent")
	assert.equal(p("workflows decision").etape, "input")
	assert.match(p("workflows decision").texte, /pause dans harness/)  // le run attend la réponse dans harness
	assert.equal(p("workflows completer").etape, "input")
	assert.deepEqual(p("terminal bilan"), { par: "terminal", etape: "commande", texte: "python3 cellule_cli.py bilan" })
	assert.equal(p("app lancer-controles").texte, "bouton « Lancer les contrôles »")
	assert.equal(p("app dossiers/DOS-F002/decision").texte, "bouton « Enregistrer la décision »")
	assert.equal(p("app associations/ASSO-001/confirmer").texte, "bouton « Confirmer l’association »")
	assert.equal(p("app pi").texte, "bouton « Expliquer cet écart » en mode « Pi réel »")
	assert.equal(p("app").texte, "page web")
	assert.equal(p("").par, "inconnu")          // événement écrit avant la colonne source
	assert.equal(p(undefined).par, "inconnu")
})

cas("la légende explique DOS-F002", () => {
	assert.equal(B.lireDossier("DOS-F002"), "dossier de la facture F002")
	assert.equal(B.lireDossier("DOS-F001-2"), "dossier de la facture F001 (2e version reçue)")
	assert.equal(B.lireDossier("autre"), null)
})

cas("le tableau blanc suit le résultat et la revue de chaque dossier", () => {
	const t = (champs) => B.suiviTableau(evt({ case_id: "DOS-F005", ...champs }))
	assert.deepEqual(t({ action: "Dossier créé" }), { dossier: "DOS-F005", statut: "a_traiter" })
	assert.equal(t({ action: "Dossier prêt pour la revue", detail: "DOS-F005 v1 : À compléter · revue En attente de complément." }).statut, "a_completer")
	assert.equal(t({ action: "Dossier prêt pour la revue", detail: "DOS-F005 v2 : Rapproché sans écart détecté · revue À revoir." }).statut, "sans_ecart")
	assert.equal(t({ action: "Dossier prêt pour la revue", detail: "DOS-F004 v1 : Doublon potentiel à examiner · revue À revoir." }).statut, "a_examiner")
	assert.equal(t({ action: "Dossier bloqué", status: "BLOQUE" }).statut, "bloque")
	assert.equal(t({ action: "Décision humaine", detail: "Accepter l’écart avec justification : « ok »." }).revue, true)
	assert.equal(t({ action: "Décision humaine", detail: "Demander une pièce ou une correction. Brouillon préparé, aucun message envoyé." }).revue, "piece")
	assert.deepEqual(B.suiviTableau(evt({ action: "Base de démonstration remise à zéro" })), { efface: true })
	assert.equal(B.suiviTableau(evt({ action: "Contrôles lancés" })), null)
})

cas("le bilan reprend les compteurs du journal", () => {
	assert.equal(B.lireBilan("6 dossier(s), 10 850,00 € HT, 2 sans écart détecté, 4 à examiner ou compléter."),
		"6 dossiers · 2 sans écart · 4 à examiner ou compléter")
	assert.equal(B.lireBilan("1 dossier(s), 120,00 € HT, 0 sans écart détecté, 0 à examiner ou compléter, 1 bloqué(s)."),
		"1 dossier · 0 sans écart · 0 à examiner ou compléter · 1 bloqué")
	const g = B.geste(evt({ function_id: "tracabilite", action: "Compteurs mis à jour", detail: "3 dossier(s)" }))
	assert.equal(g.bilan, "3 dossiers")
})

cas("rejouer part des dossiers créés juste avant le dernier lot", () => {
	const a = (action) => ({ action })
	assert.equal(B.debutDernierLot([a("Dossier créé"), a("Lot reçu"), a("x"), a("Dossier créé"), a("Dossier créé"), a("Lot reçu"), a("y")]), 3)
	assert.equal(B.debutDernierLot([a("x"), a("Base de démonstration remise à zéro"), a("y")]), 2)
	assert.equal(B.debutDernierLot([]), 0)
})

const chemin = process.argv[2]
if (chemin) {
	const { evenements, attendu } = JSON.parse(readFileSync(chemin, "utf8"))
	const fonctionsVues = new Set()

	cas(`les ${evenements.length} événements du journal ont un geste précis`, () => {
		for (const e of evenements) {
			const g = B.geste(e)
			assert.ok(B.ORDRE.includes(g.qui), e.action)
			assert.ok(STYLES.has(g.bulle.style), e.action)
			assert.ok(g.bulle.texte.length > 0 && g.bulle.texte.length <= 30, `${e.action} : « ${g.bulle.texte} »`)
			const repli = e.action.length > 26 ? e.action.slice(0, 25) + "…" : e.action
			assert.notEqual(g.bulle.texte, repli[0].toLowerCase() + repli.slice(1), `bulle par défaut pour « ${e.action} »`)
			assert.ok(g.duree > 0)
			assert.ok(["workflows", "app"].includes(g.pilote.par), `${e.action} : source « ${e.source} »`)
			if (g.agit === "pi") assert.equal(g.pilote.etape, "agent", e.action)               // dans le run, Pi passe par une étape agent
			if (g.agit === "humain" && g.pilote.par === "workflows") assert.equal(g.pilote.etape, "input", e.action)
			fonctionsVues.add(g.qui)
		}
		assert.deepEqual([...fonctionsVues].sort(), [...B.ORDRE].sort())   // tout le monde travaille dans ce journal
	})

	cas("pour chaque dossier, le geste suit l’ordre des étapes 01 → 07", () => {
		let chaines = 0
		evenements.forEach((e, i) => {
			if (e.action !== "Contexte transmis") return
			const suite = evenements.slice(i, i + 8).map(B.qui)
			assert.deepEqual(suite, B.ETAPES, e.detail)
			assert.ok(evenements.slice(i, i + 8).every((x) => x.case_id === e.case_id))
			chaines++
		})
		assert.equal(chaines, attendu.chaines)
	})

	cas("le tableau blanc finit dans l’état des dossiers de l’app", () => {
		const postits = new Map()
		for (const e of evenements) {
			const t = B.suiviTableau(e)
			if (!t) continue
			if (t.efface) { postits.clear(); continue }
			const p = postits.get(t.dossier) || { statut: "a_traiter", revue: false }
			if (t.statut) p.statut = t.statut
			if (t.revue !== undefined) p.revue = t.revue
			postits.set(t.dossier, p)
		}
		assert.deepEqual(Object.fromEntries(postits), attendu.postits)
	})
}

console.log(`${n} cas vérifiés`)
