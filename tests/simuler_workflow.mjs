// Exécute .workflows/scripts/controle-factures.js hors de workflows, pour les tests :
// sh et ok lancent vraiment les commandes, agent et input sont simulés.
// Pas de durabilité ni de host harness ici : seul workflows sur un vrai poste le fait.
//   ARGS='{"ia":true}' AGENT=valide|faux REPONSES='["demander", …]' node tests/simuler_workflow.mjs <script>
import { execFileSync } from "node:child_process"
import { readFileSync } from "node:fs"

const script = process.argv[2]
const args = { auteur: "Contrôleur", ...JSON.parse(process.env.ARGS || "{}") }
const reponses = JSON.parse(process.env.REPONSES || "[]")
const modeAgent = process.env.AGENT || "valide"
const appels = { analyse: 0, input: 0 }

const corps = readFileSync(script, "utf8").replace(/^export const meta/m, "const meta")

const sh = async (cmd) => {
	const sortie = Array.isArray(cmd)
		? execFileSync(cmd[0], cmd.slice(1), { encoding: "utf8" })
		: execFileSync("sh", ["-c", cmd], { encoding: "utf8" })
	return sortie.replace(/\n$/, "")
}
const ok = async (cmd) => {
	try {
		execFileSync("sh", ["-c", cmd], { stdio: "ignore" })
		return true
	} catch {
		return false
	}
}
const agent = async (prompt, options) => {
	if (options?.as !== "analyse" || !options?.schema) throw new Error("agent appelé sans rôle connu ou sans schéma")
	if (/evaluation|expected_status|resultats-attendus/.test(prompt)) throw new Error("le prompt contient les résultats attendus")
	appels[options.as]++
	const repere = "Données du dossier :"
	const fin = prompt.indexOf("\n\nTa note précédente :")
	const donnees = JSON.parse(prompt.slice(prompt.indexOf(repere) + repere.length, fin === -1 ? undefined : fin))
	const refs = donnees.preuves.map((p) => p.id).slice(0, 2)
	if (modeAgent === "faux") {
		return {
			invoice_document_id: donnees.dossier,
			explanation: "Écart de 999,00 € HT relevé sur cette facture.",
			proposed_next_action: "Vérifier le prix.",
			evidence_refs: refs,
			limitations: [],
		}
	}
	return {
		invoice_document_id: donnees.dossier,
		explanation: "Les règles signalent un point à examiner sur ce dossier. Les preuves citées montrent la source.",
		proposed_next_action: donnees.resultat_calcule.prochaine_action_des_regles,
		evidence_refs: refs,
		limitations: ["Note simulée pour les tests"],
	}
}
const input = async (question) => {
	appels.input++
	if (!reponses.length) throw new Error(`plus de réponse prévue pour : ${question}`)
	const reponse = reponses.shift()
	console.error(`? ${question}\n> ${reponse}`)
	return reponse
}
const phase = (texte) => console.error(`◉ ${texte}`)
const log = (texte) => console.error(`  ${texte}`)
const title = () => {}

const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor
const executer = new AsyncFunction("args", "sh", "ok", "agent", "input", "phase", "log", "title", corps)
try {
	const resultat = await executer(args, sh, ok, agent, input, phase, log, title)
	console.log(JSON.stringify({ resultat, appels }))
} catch (erreur) {
	console.log(JSON.stringify({ erreur: String(erreur.message || erreur), appels }))
}
