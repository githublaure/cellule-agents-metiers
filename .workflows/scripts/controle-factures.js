// Contrôle des 6 factures fictives de la cellule d'agents métiers, comme un run workflows.
// Les règles de l'app Python (cellule_cli.py) calculent statuts et montants : c'est la référence.
// Avec --ia, un agent du rôle « analyse » rédige une note pour chaque écart, dans une session du host
// harness, et l'app la valide avant de l'enregistrer : une note qui cite un mauvais chiffre est rejetée.
// Une note rejetée est réécrite une fois avec les erreurs relevées par l'app : 2 tours au plus.
// Chaque écart attend une décision humaine (input) et DOS-F005 attend ses pièces : le run se met en pause,
// puis `workflows resume <run-id> --answer <texte>` le reprend là où il s'est arrêté.
// La page http://127.0.0.1:8765 (python3 app.py) lit la même base et montre tout en direct.
export const meta = {
	description: "Contrôle les factures de la cellule : règles, note d'agent relue par l'app avec --ia, décisions humaines, reprise de F005.",
	args: {
		ia: { type: "boolean" },
		auteur: { type: "string", default: "Contrôleur" },
	},
}

const NOTE = {
	type: "object",
	additionalProperties: false,
	required: ["invoice_document_id", "explanation", "proposed_next_action", "evidence_refs", "limitations"],
	properties: {
		invoice_document_id: { type: "string", minLength: 1 },
		explanation: { type: "string", minLength: 10, maxLength: 1200 },
		proposed_next_action: { type: "string", minLength: 5, maxLength: 400 },
		evidence_refs: { type: "array", minItems: 1, uniqueItems: true, items: { type: "string", minLength: 1 } },
		limitations: { type: "array", maxItems: 4, items: { type: "string", maxLength: 300 } },
		draft_request: { type: "string", maxLength: 1000 },
	},
}

const TOURS = 2

const cellule = async (...mots) => JSON.parse(await sh(["python3", "cellule_cli.py", ...mots]))

title("Contrôle des factures fournisseurs")

if (args.ia && (await ok("test -d evaluation"))) {
	throw new Error(
		"evaluation/ (les résultats attendus) est dans ce dossier et l'agent a des outils : il pourrait le lire. " +
			"Lance le run --ia depuis une copie sans evaluation/ : python3 cellule_cli.py copie-demo ../cellule-demo",
	)
}

phase("01 Lecture et qualification")
const lot = await cellule("charger")
log(`${lot.compteurs.dossiers} dossiers · ${lot.compteurs.total} · ${lot.nouvelles_pieces} nouvelles pièces`)

phase("02 à 04 Référentiel, rapprochement, cohérence")
const controle = await cellule("controler")
for (const d of controle.dossiers) log(`${d.case_id} · ${d.libelle}`)

phase(args.ia ? "05 Analyse des écarts · agent puis app" : "05 Analyse des écarts · règles")
const aExaminer = controle.dossiers.filter((d) => d.a_examiner)
const notes = []
for (const d of aExaminer) {
	if (!args.ia) {
		await cellule("expliquer", d.case_id)
		log(`${d.case_id} · note par règles`)
		continue
	}
	const { prompt } = await cellule("prompt", d.case_id)
	let consigne = prompt
	let bilan = ""
	for (let tour = 1; tour <= TOURS; tour++) {
		const note = await agent(consigne, { as: "analyse", schema: NOTE, settle: true })
		const issue = await cellule("note-ia", d.case_id, JSON.stringify(note), "--tour", String(tour))
		if (issue.status === "OK") {
			bilan = `tour ${tour} · note validée par l'app`
			log(`${d.case_id} · ${bilan}`)
			break
		}
		bilan = `tour ${tour} · note rejetée par l'app : ${issue.errors[0]}`
		log(`${d.case_id} · ${bilan}`)
		const remarques = issue.errors
		consigne =
			`${prompt}\n\nTa note précédente :\n${JSON.stringify(note, null, 2)}\n\n` +
			`À corriger :\n- ${remarques.join("\n- ")}\n\nRéécris la note en tenant compte de ces remarques.`
	}
	notes.push(`${d.case_id} · ${bilan}`)
}

phase("06 Circuit de validation")
const decisions = []
for (const d of aExaminer) {
	let decision = null
	for (let essai = 1; essai <= 3 && !decision?.ok; essai++) {
		const consigne = essai === 1 ? "" : `(${decision.message}) `
		const reponse = await input(`${consigne}${d.case_id} · ${d.resume} · réponds demander, accepter <raison> ou valider`)
		decision = await cellule("decision", d.case_id, reponse, args.auteur)
	}
	const ligne = decision.ok ? `${d.case_id} · ${decision.libelle}` : `${d.case_id} · sans décision : ${decision.message}`
	log(ligne)
	decisions.push(ligne)
}

phase("Pièces manquantes")
const reprises = []
for (const d of controle.dossiers.filter((x) => x.a_completer)) {
	const reponse = await input(`${d.case_id} · ${d.resume} · réponds reçues quand la commande et la réception sont arrivées`)
	if (/re[çc]u|oui/i.test(reponse)) {
		const reprise = await cellule("completer", d.case_id, args.auteur)
		const ligne = reprise.ok ? `${d.case_id} · repris en v${reprise.version} · ${reprise.libelle}` : `${d.case_id} · ${reprise.message}`
		log(ligne)
		reprises.push(ligne)
	} else {
		log(`${d.case_id} · reste à compléter`)
		reprises.push(`${d.case_id} · reste à compléter`)
	}
}

phase("07 Traçabilité et pilotage")
const bilan = await cellule("bilan")
const n = bilan.compteurs
log(`${n.sans_ecart} sans écart · ${n.a_examiner_ou_completer} à examiner ou compléter`)

return {
	status: "done",
	report: [
		`${n.dossiers} dossiers · ${n.total}`,
		`${n.sans_ecart} sans écart · ${n.a_examiner_ou_completer} à examiner ou compléter`,
		...notes,
		...decisions,
		...reprises,
		"journal et preuves : python3 app.py puis http://127.0.0.1:8765",
	],
}
