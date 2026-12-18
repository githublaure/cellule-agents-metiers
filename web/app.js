"use strict";
/* Cellule d’agents métiers · interface. Tout l’état vient de l’API locale (SQLite) : rien n’est simulé ici. */

const S = { etat: null, pi: null, vue: "cellule", dossier: null, detail: null, version: null, journal: null,
            filtres: { dossier: "", fonction: "", mode: "" }, piOuvert: false, poll: null };

const LIB = {
  resultat: { RAPPROCHE_SANS_ECART_DETECTE: "Rapproché sans écart détecté", ECART_A_EXAMINER: "Écart à examiner",
              DOUBLON_POTENTIEL_A_EXAMINER: "Doublon potentiel à examiner", A_COMPLETER: "À compléter" },
  revue: { A_REVOIR: "À revoir", EN_ATTENTE_COMPLEMENT: "En attente de complément", REVUE_ENREGISTREE: "Revue enregistrée" },
  execution: { A_TRAITER: "À traiter", EN_COURS: "En cours", TERMINE: "Terminé", BLOQUE: "Bloqué" },
  evt: { OK: "Terminé", ATTENTION: "Constat à examiner", BLOQUE: "Bloqué", ERREUR: "Erreur", EN_ATTENTE: "En attente d’une action humaine",
         EN_COURS: "En cours", NON_EXECUTEE: "Non exécutée", INFO: "Information" },
  mode: { DETERMINISTE: "Code / règles", PI: "Pi", HUMAIN: "Humain" },
  check: { PASS: "Conforme", FAIL: "Écart", NOT_EVALUATED: "Non évalué" },
  montants: { invoice_amount: "Montant facturé", ordered_amount_for_billed_quantity: "Montant commandé pour la quantité facturée",
              price_difference: "Écart de prix", unmatched_amount: "Montant à justifier", candidate_duplicate_amount: "Montant du doublon potentiel",
              amount_above_order: "Montant au-delà de la commande" },
  quantites: { invoiced_quantity: "Quantité facturée", received_quantity: "Quantité enregistrée reçue", unmatched_quantity: "Quantité à justifier",
               quantity_above_order: "Quantité au-delà de la commande" },
};
const CLASSE_RESULTAT = { RAPPROCHE_SANS_ECART_DETECTE: "p-ok", ECART_A_EXAMINER: "p-attention", DOUBLON_POTENTIEL_A_EXAMINER: "p-attention", A_COMPLETER: "p-completer" };
const CLASSE_EVT = { OK: "p-ok", ATTENTION: "p-attention", BLOQUE: "p-erreur", ERREUR: "p-erreur", EN_ATTENTE: "p-humain", EN_COURS: "p-cours", NON_EXECUTEE: "p-neutre", INFO: "p-neutre" };
const CLASSE_REVUE = { A_REVOIR: "p-humain", EN_ATTENTE_COMPLEMENT: "p-completer", REVUE_ENREGISTREE: "p-ok" };

/* ── Outils ── */
const $ = (sel) => document.querySelector(sel);
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmtEur = new Intl.NumberFormat("fr-FR", { style: "currency", currency: "EUR" });
const eur = (minor) => (minor === null || minor === undefined ? "" : fmtEur.format(minor / 100));
let fmtHeure, fmtDate;
try {
  fmtHeure = new Intl.DateTimeFormat("fr-FR", { timeZone: "Europe/Paris", hour: "2-digit", minute: "2-digit", second: "2-digit" });
  fmtDate = new Intl.DateTimeFormat("fr-FR", { timeZone: "Europe/Paris", day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit" });
} catch (e) {
  fmtHeure = new Intl.DateTimeFormat("fr-FR", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
  fmtDate = new Intl.DateTimeFormat("fr-FR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit" });
}
const heure = (iso) => (iso ? fmtHeure.format(new Date(iso)) : "");
const date = (iso) => (iso ? fmtDate.format(new Date(iso)) : "");
const puce = (classe, texte) => `<span class="puce ${classe}">${esc(texte)}</span>`;
const puceResultat = (s) => (s ? puce(CLASSE_RESULTAT[s] || "p-neutre", LIB.resultat[s] || s) : puce("p-neutre", "Pas de résultat"));
const puceRevue = (s) => (s ? puce(CLASSE_REVUE[s] || "p-neutre", "Revue : " + (LIB.revue[s] || s)) : "");
const puceExec = (s) => puce(s === "BLOQUE" ? "p-erreur" : s === "TERMINE" ? "p-neutre" : "p-cours", "Exécution : " + (LIB.execution[s] || s));
const auteurMemo = () => { try { return localStorage.getItem("cellule.auteur") || ""; } catch (e) { return ""; } };
const memoAuteur = (v) => { try { localStorage.setItem("cellule.auteur", v); } catch (e) { /* stockage indisponible */ } };

function toast(message, erreur = false) {
  const el = document.createElement("div");
  el.className = "toast" + (erreur ? " erreur" : "");
  el.textContent = message;
  const zone = $("#toasts");
  zone.appendChild(el);
  while (zone.children.length > 3) zone.firstElementChild.remove();
  setTimeout(() => el.remove(), erreur ? 9000 : 4000);
}

async function api(chemin, corps) {
  const options = corps === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(corps) };
  let r;
  try {
    r = await fetch(chemin, options);
  } catch (e) {
    throw new Error("Application injoignable : le serveur local est-il lancé ?");
  }
  const data = await r.json().catch(() => ({ ok: false, message: "Réponse illisible du serveur." }));
  if (!r.ok || data.ok === false) throw new Error(data.message || `Erreur ${r.status}`);
  return data;
}

async function action(bouton, fn) {
  if (bouton) { bouton.disabled = true; bouton.classList.add("occupe"); }
  try { await fn(); } catch (e) { toast(e.message, true); }
  finally { if (bouton) { bouton.disabled = false; bouton.classList.remove("occupe"); } await rafraichir(); }
}

/* ── Chargement ── */
async function rafraichir() {
  try {
    const r = await api("/api/etat");
    if (!S.pi && r.pi.pilotage) S.vue = "bureau";
    S.etat = r.etat; S.pi = r.pi;
    if (S.dossier && S.vue === "dossiers") {
      const d = await api(`/api/dossiers/${encodeURIComponent(S.dossier)}`).catch(() => null);
      S.detail = d ? d.dossier : null;
      if (!S.detail) S.dossier = null;
    }
    if (S.vue === "journal") S.journal = await api(`/api/journal${S.filtres.dossier ? "?dossier=" + encodeURIComponent(S.filtres.dossier) : ""}`);
  } catch (e) { toast(e.message, true); }
  rendre();
  clearTimeout(S.poll);
  if (S.pi && S.pi.en_cours) S.poll = setTimeout(rafraichir, 2000);
}

function rendre() {
  if (!S.etat) return;
  rendreMode(); rendreKpis();
  document.querySelectorAll(".onglets button").forEach((b) => b.classList.toggle("actif", b.dataset.vue === S.vue));
  for (const v of ["cellule", "bureau", "dossiers", "journal"]) $(`#vue-${v}`).hidden = v !== S.vue;
  if (S.vue === "bureau") {
    Bureau.montrer($("#vue-bureau"), S.etat).then(() => {
      if (S.pi.pilotage && S.vue === "bureau") Pilotage.montrer();
    });
  } else { Pilotage.cacher(); Bureau.cacher(); }
  if (S.vue === "cellule") rendreCellule();
  if (S.vue === "dossiers") rendreDossiers();
  if (S.vue === "journal") rendreJournal();
}

/* ── Mode et Pi ── */
function textePi() {
  const p = S.pi, d = p.detection, cfg = p.config || {};
  if (p.en_cours) return "<strong>Appel Pi en cours</strong> · état réel enregistré";
  const der = p.dernier_appel;
  const derTxt = der ? ` · dernier appel réel : <strong>${der.status === "OK" ? "réussi" : der.status === "REJETEE" ? "note rejetée" : "en échec"}</strong> le ${esc(date(der.finished_at))}${der.meta && der.meta.model ? " (" + esc(der.meta.model) + ")" : ""}` : " · aucun appel réel effectué";
  if (!d) return "Pi non vérifié" + derTxt;
  if (!d.disponible) return `Pi indisponible : ${esc(d.erreur)}` + derTxt;
  if (!cfg.modele) return `Pi détecté ${esc(d.version || "")} · <strong>modèle non configuré</strong>` + derTxt;
  return `Pi ${esc(d.version || "")} · ${esc(cfg.fournisseur ? cfg.fournisseur + "/" : "")}${esc(cfg.modele)}` + derTxt;
}

function rendreMode() {
  const mode = S.pi.mode;
  if (S.pi.pilotage) {
    document.querySelectorAll('[data-action="charger"],[data-action="controler"]').forEach(b => b.hidden = true);
    $("#mode").textContent = "Pilotage local · Pi et Qwen3 · décisions humaines";
    $("#pi-panneau").hidden = true;
    return;
  }
  if (S.pi.public) {
    $("#mode").innerHTML = `<div class="etat-pi">Version en ligne · explications produites par des règles · mode Pi désactivé · votre démo n’est visible que par vous</div>`;
    $("#pi-panneau").hidden = true;
    return;
  }
  $("#mode").innerHTML = `
    <div class="segment" role="group" aria-label="Mode d’exécution">
      <button type="button" data-mode="DETERMINISTE" class="${mode === "DETERMINISTE" ? "actif" : ""}">Mode démonstration déterministe</button>
      <button type="button" data-mode="PI" class="${mode === "PI" ? "actif" : ""}">Mode Pi réel</button>
    </div>
    <div class="etat-pi">${mode === "DETERMINISTE" ? "Explications produites par des règles · sans Pi, sans clé, sans réseau" : textePi()}
      ${mode === "PI" ? ` · <a href="#" id="ouvrir-pi">${S.piOuvert ? "masquer" : "configurer"}</a>` : ""}</div>`;
  const panneau = $("#pi-panneau");
  panneau.hidden = !(mode === "PI" && S.piOuvert);
  if (!panneau.hidden) {
    const c = S.pi.config || {}, d = S.pi.detection;
    panneau.innerHTML = `
      <form id="form-pi">
        <label>Commande<input name="binaire" value="${esc(c.binaire || "pi")}"></label>
        <label>Fournisseur<input name="fournisseur" value="${esc(c.fournisseur || "")}" placeholder="ex. anthropic"></label>
        <label>Modèle (obligatoire)<input name="modele" value="${esc(c.modele || "")}" placeholder="identifiant exact"></label>
        <label>Réflexion (facultatif)<input name="reflexion" value="${esc(c.reflexion || "")}" placeholder="off, low…"></label>
        <label>Extension (facultatif)<input name="extension" value="${esc(c.extension || "")}" placeholder="ex. ~/.pi/agent/git/github.com/earendil-works/pi-claude-code"></label>
        <button type="submit">Enregistrer</button>
        <button type="button" id="verifier-pi" class="principal">Vérifier Pi</button>
      </form>
      <div class="detection">${d ? `Vérifié le ${esc(date(d.verifie_le))} : ${d.disponible ? "commande trouvée" : "indisponible"}${d.version ? " · version " + esc(d.version) : ""}${d.erreur ? " · " + esc(d.erreur) : ""}${d.options && d.options.length ? "<br>Options d’isolement lues dans l’aide locale : " + d.options.filter((o) => o.startsWith("--no")).map((o) => `<span class="tag">${esc(o)}</span>`).join("") : ""}` : "Pi n’a pas encore été vérifié. La présence de la commande ne prouve pas qu’un appel fonctionne."}
        <br>Une demande à la fois · délai total 60 s · 2 lancements au plus · Pi ne reçoit que le dossier et les résultats calculés.</div>`;
  }
}

/* ── Compteurs ── */
function rendreKpis() {
  const c = S.etat.compteurs;
  $("#kpis").innerHTML = `
    <div class="kpi"><div class="val">${c.dossiers}</div><div class="lib">dossiers</div></div>
    <div class="kpi"><div class="val">${eur(c.total_ht_minor)}</div><div class="lib">total facturé HT</div></div>
    <div class="kpi accent"><div class="val">${c.sans_ecart}</div><div class="lib">sans écart détecté</div></div>
    <div class="kpi"><div class="val">${c.a_examiner_ou_completer}</div><div class="lib">à examiner ou compléter${c.bloques ? ` · ${c.bloques} bloqué(s)` : ""}${c.a_traiter ? ` · ${c.a_traiter} à traiter` : ""}</div></div>
    <p class="kpi-note">Compteurs calculés sur la dernière analyse de chaque dossier. Les montants signalés ne sont ni des économies ni une estimation du risque.</p>`;
}

/* ── Vue cellule ── */
function rendreCellule() {
  const e = S.etat, f = e.fonctions, orch = f[0], p = e.pieces;
  const n = (t) => (p[t] ? p[t].documents : 0);
  const revues = {};
  e.dossiers.forEach((d) => { if (d.review_status) revues[d.review_status] = (revues[d.review_status] || 0) + 1; });
  const etatCarte = (x) => (x.dernier ? puce(CLASSE_EVT[x.dernier.status] || "p-neutre", LIB.evt[x.dernier.status] || x.dernier.status) : puce("p-neutre", "Pas encore sollicitée"));
  $("#vue-cellule").innerHTML = `
    <div class="flux">
      <div class="bloc"><h3>Documents d’entrée</h3><ul>
        <li><b>${n("invoice")}</b> factures</li><li><b>${n("purchase_order")}</b> commandes</li><li><b>${n("goods_receipt")}</b> réceptions</li>
        <li><b>${n("supplier")}</b> fournisseurs au référentiel</li><li><b>${n("history")}</b> enregistrement(s) d’historique</li></ul></div>
      <div class="fleche">→</div>
      <div class="bloc orchestrateur">
        <h3>${esc(orch.nom)}</h3><p class="mission">${esc(orch.mission)}</p>
        <div class="etat">${etatCarte(orch)} <span class="tag exec">Exécution : ${esc(orch.execution)}</span></div>
        <div class="dernier-detail">${orch.dernier ? `<b>${esc(orch.dernier.action)}</b> · ${esc(orch.dernier.detail)}<br>${esc(date(orch.dernier.at))}` : "Aucun événement : chargez le jeu."}</div>
      </div>
      <div class="fleche">→</div>
      <div class="bloc sortie"><h3>Dossier de contrôle</h3><ul>
        <li>Preuves et synthèse par dossier</li>
        <li><b>${revues.A_REVOIR || 0}</b> à revoir · <b>${revues.EN_ATTENTE_COMPLEMENT || 0}</b> en attente de complément</li>
        <li><b>${revues.REVUE_ENREGISTREE || 0}</b> revue(s) enregistrée(s)</li></ul></div>
    </div>
    <h2 class="titre-section">7 fonctions spécialisées, modèles et outils partagés</h2>
    <div class="grille-fonctions">
      ${f.slice(1).map((x) => `
        <article class="fonction" data-fonction="${esc(x.id)}" title="Voir les événements de cette fonction">
          <h4><span class="num">${esc(x.num)}</span>${esc(x.nom)}</h4>
          <p class="mission">${esc(x.mission)}</p>
          <div class="ligne">${etatCarte(x)} <span class="tag exec">Exécution : ${esc(x.execution)}</span></div>
          ${x.dernier ? `
            <div class="ligne">Dernier dossier : <b>${esc(x.dernier.case_id || "lot")}</b>${x.dernier.analysis_version ? " · v" + x.dernier.analysis_version : ""} · ${esc(LIB.mode[x.dernier.mode] || x.dernier.mode)}</div>
            <div class="dernier">${esc(x.dernier.action)} : ${esc(x.dernier.detail)}</div>
            <div class="quand">${esc(date(x.dernier.at))}${x.dernier.duration_ms !== null && x.dernier.duration_ms !== undefined ? " · " + String(x.dernier.duration_ms).replace(".", ",") + " ms" : ""} · ${x.nb} événement(s)</div>`
            : `<div class="quand">Aucun événement enregistré</div>`}
        </article>`).join("")}
    </div>
    <p class="note-bas">Chaque carte affiche le dernier événement réellement enregistré pour sa fonction. Les sept fonctions sont des modules Python, pas sept modèles : seule l’analyse des écarts peut faire appel à Pi, sur demande.</p>`;
}

/* ── Vue dossiers ── */
function rendreDossiers() {
  const ds = S.etat.dossiers;
  if (!ds.length) { $("#vue-dossiers").innerHTML = `<div class="vide">Aucun dossier. Cliquez sur « Charger le jeu », puis « Lancer les contrôles ».</div>`; return; }
  const lignes = ds.map((d) => `
    <tr class="cliquable ${d.case_id === S.dossier ? "selection" : ""}" data-dossier="${esc(d.case_id)}">
      <td><b>${esc(d.case_id)}</b><br><span class="tag">${esc(d.invoice_document_id)}</span></td>
      <td>${esc(d.fournisseur)}</td>
      <td class="montant">${eur(d.total_ht_minor)}</td>
      <td>${puceResultat(d.proposed_status)}${d.anomalies.length > 1 ? `<br><small>${d.anomalies.length} constats</small>` : ""}</td>
      <td>${d.review_status ? puce(CLASSE_REVUE[d.review_status], LIB.revue[d.review_status]) : ""}</td>
      <td>${esc(LIB.execution[d.execution_status] || d.execution_status)}${d.version ? " · v" + d.version : ""}${d.versions > 1 ? ` <small>(${d.versions} versions)</small>` : ""}</td>
      <td>${esc(d.next_action)}${d.reprise_disponible ? `<br>${puce("p-humain", "Reprise disponible")}` : ""}${d.association === "PROPOSED" ? `<br>${puce("p-humain", "Association à confirmer")}` : ""}</td>
    </tr>`).join("");
  $("#vue-dossiers").innerHTML = `
    <div class="dossiers">
      <table>
        <thead><tr><th>Dossier</th><th>Fournisseur fictif</th><th class="montant">Montant HT</th><th>Résultat métier</th><th>Revue humaine</th><th>Exécution</th><th>Prochaine action</th></tr></thead>
        <tbody>${lignes}</tbody>
      </table>
      <div id="detail">${S.detail ? rendreDetail() : `<div class="vide">Sélectionnez un dossier pour ouvrir ses pièces, ses preuves et ses actions.</div>`}</div>
    </div>`;
}

function rendreDetail() {
  const d = S.detail, analyses = d.analyses, courante = analyses[0];
  if (!courante) return `<div class="detail"><h2>${esc(d.case.case_id)}</h2><div class="bandeau info">Dossier à traiter : lancez les contrôles.</div></div>`;
  const a = analyses.find((x) => x.version === S.version) || courante;
  const ancienne = a !== courante;
  const r = a.result;
  const ds = S.etat.dossiers.find((x) => x.case_id === d.case.case_id) || {};
  const versions = analyses.length > 1 ? `<div class="versions">Version :
      ${analyses.map((x) => `<button type="button" data-version="${x.version}" class="${x === a ? "actif" : ""}">v${x.version}${x === courante ? " (actuelle)" : ""}</button>`).join("")}</div>` : "";
  let html = `<div class="detail">
    <div class="detail-tete">
      <div>
        <h2>${esc(d.case.case_id)} · facture ${esc(d.case.invoice_document_id)}</h2>
        <div class="sous">${esc(ds.fournisseur || d.case.supplier_id)} · ${eur(d.case.total_ht_minor)} HT · analyse ${esc(a.analysis_id)} du ${esc(date(a.created_at))}</div>
        <div class="puces">${a.proposed_status ? puceResultat(a.proposed_status) : ""} ${puceRevue(a.review_status)} ${puceExec(a.execution_status)}</div>
      </div>
      <div>${versions}<div style="margin-top:8px"><a class="bouton" href="/api/export/dossier/${encodeURIComponent(d.case.case_id)}">Exporter le dossier</a></div></div>
    </div>`;
  if (ancienne) html += `<div class="bandeau info">Version ${a.version} conservée, en consultation. La référence est la version ${courante.version}.</div>`;
  if (a.execution_status === "BLOQUE") html += `<div class="bandeau attention"><b>Contrôle bloqué :</b> ${esc(a.error)} Aucun résultat métier n’est inventé.</div>`;
  if (r && r.proposed_status === "RAPPROCHE_SANS_ECART_DETECTE") html += `<div class="bandeau ok">Aucun écart détecté avec les règles du jeu. Cela ne vaut pas bon à payer.</div>`;

  html += `<div class="colonnes"><div>`;
  if (r) {
    html += `<div class="section"><h3>Constats${r.anomalies.length > 1 ? ` (${r.anomalies.length}, tous conservés)` : ""}</h3>
      ${r.anomalies.length ? r.anomalies.map((x) => `<div class="anomalie"><code>${esc(x.code)}</code><br>${esc(x.detail)}<br>${x.evidence_refs.map((e) => `<span class="tag">${esc(e)}</span>`).join("")}</div>`).join("") : "<p>Aucune anomalie.</p>"}
      <p><b>Prochaine action proposée :</b> ${esc(r.next_action)}</p></div>`;
    const m = r.calculated_amounts_ht_minor || {}, q = r.calculated_quantities || {};
    if (Object.keys(m).length || Object.keys(q).length) {
      html += `<div class="section"><h3>Montants et quantités calculés</h3><div class="montants">
        ${Object.entries(m).map(([k, v]) => `<div class="montant-carte"><div class="v">${eur(v)} HT</div><div class="l">${esc(LIB.montants[k] || k)}</div></div>`).join("")}
        ${Object.entries(q).map(([k, v]) => `<div class="montant-carte"><div class="v">${esc(String(v).replace(".", ","))}</div><div class="l">${esc(LIB.quantites[k] || k)}</div></div>`).join("")}
      </div><p class="note-bas">Calculs en centimes entiers, à partir des valeurs des pièces.</p></div>`;
    }
    html += `<div class="section"><h3>Valeurs comparées</h3><table>
      <thead><tr><th>Contrôle</th><th>Résultat</th><th>Détail</th><th>Preuves</th></tr></thead><tbody>
      ${r.checks.map((c) => `<tr><td><code>${esc(c.check_id)}</code></td><td>${puce(c.status === "PASS" ? "p-ok" : c.status === "FAIL" ? "p-attention" : "p-neutre", LIB.check[c.status])}</td><td>${esc(c.detail)}</td><td>${c.evidence_refs.map((e) => `<span class="tag">${esc(e)}</span>`).join("")}</td></tr>`).join("")}
      </tbody></table></div>`;
    html += `<div class="section"><h3>Preuves</h3><table>
      <thead><tr><th>Preuve</th><th>Source</th><th>Champ</th><th>Valeur lue</th></tr></thead><tbody>
      ${r.evidence.map((p) => `<tr><td><span class="tag">${esc(p.evidence_id)}</span></td><td><b>${esc(p.source_id)}</b></td><td><code>${esc(p.field_path)}</code></td><td><code>${esc(JSON.stringify(p.observed_value))}</code></td></tr>`).join("")}
      </tbody></table></div>`;
  }
  html += `<div class="section"><h3>Pièces utilisées par cette analyse</h3>
    ${Object.entries(a.sources || {}).map(([id, c]) => `<details><summary>${esc(id)}</summary><pre>${esc(JSON.stringify(c, null, 2))}</pre></details>`).join("")}
    <p class="note-bas">Empreinte des entrées <code>${esc(a.input_hash.slice(0, 16))}…</code> · règles ${esc(a.rules_version)}</p></div>`;
  html += `</div><div>`;

  html += rendreAssociation(d, courante);
  if (!ancienne && courante.execution_status === "TERMINE") html += rendreExplication(d, courante);
  html += rendreRevue(d, courante, ancienne);
  html += `</div></div></div>`;
  return html;
}

function rendreAssociation(d, courante) {
  let html = "";
  const assocs = d.associations || [];
  const aCompleter = courante && courante.proposed_status === "A_COMPLETER";
  if (!assocs.length && !aCompleter && !d.reprise_disponible) return "";
  html += `<div class="section"><h3>Pièces complémentaires et reprise</h3>`;
  if (!assocs.length && aCompleter) {
    html += `<p>Aucune pièce complémentaire reçue pour ce dossier.</p>`;
    if (d.case.invoice_document_id === "F005" && !S.etat.complement_charge) html += `<button type="button" data-action="complement">Ajouter les pièces F005</button>`;
  }
  for (const a of assocs) {
    html += `<div class="association"><div class="chaine">${esc(a.invoice_document_id)} ↔ ${esc(a.purchase_order_document_id)} ↔ ${esc((a.goods_receipt_document_ids || []).join(", "))}</div>
      <div>${a.status === "CONFIRMED" ? puce("p-ok", "Confirmée") + ` par <b>${esc(a.confirmed_by)}</b> le ${esc(date(a.confirmed_at))}` : puce("p-humain", "Proposée : confirmation humaine requise")}</div>
      <p class="note-bas">${esc(a.reason || "")} La facture source n’est pas modifiée : sa référence de commande reste vide.</p>`;
    if (a.status !== "CONFIRMED") {
      html += `<form class="formulaire" data-form="confirmer" data-association="${esc(a.association_id)}">
        <label>Votre nom<input type="text" name="auteur" value="${esc(auteurMemo())}" required></label>
        <button type="submit" class="principal">Confirmer l’association</button></form>`;
    }
    html += `</div>`;
  }
  if (d.reprise_disponible) {
    html += `<div class="bandeau info">De nouvelles données confirmées concernent ce dossier. La reprise crée une nouvelle version et conserve la précédente.</div>
      <p><button type="button" class="turquoise" data-action="reprendre" data-dossier="${esc(d.case.case_id)}">Reprendre le dossier</button></p>`;
  }
  return html + `</div>`;
}

function rendreExplication(d, courante) {
  const mode = S.pi.mode;
  const notes = (d.notes || []).filter((n) => n.analysis_id === courante.analysis_id).slice().reverse();
  const libelle = courante.proposed_status === "RAPPROCHE_SANS_ECART_DETECTE" ? "Expliquer ce résultat" : "Expliquer cet écart";
  let html = `<div class="section"><h3>Analyse des écarts · explication</h3>
    <p><button type="button" class="principal" data-action="expliquer" data-mode="${mode === "PI" ? "PI" : "REGLES"}" ${S.pi.en_cours ? "disabled" : ""}>${libelle}${mode === "PI" ? " avec Pi" : ""}</button>
    ${mode === "PI" ? ` <button type="button" data-action="expliquer" data-mode="REGLES">Explication par règles</button>` : ""}</p>
    <p class="note-bas">L’explication est séparée des résultats calculés : elle ne modifie ni le statut, ni les montants.</p>`;
  for (const n of notes) html += rendreNote(n);
  return html + `</div>`;
}

function rendreNote(n) {
  const c = n.note, m = n.meta || {};
  if (n.mode === "PI" && n.status === "EN_COURS") return `<div class="note-carte pi"><div class="entete-note">${puce("p-cours", "Appel Pi en cours")} <span>lancé à ${esc(heure(n.created_at))}</span></div>Les résultats déterministes restent affichés et utilisables pendant l’appel.</div>`;
  let tete;
  if (n.mode === "REGLES") tete = `${puce("p-ok", "Explication par règles")} <span>mode démonstration déterministe · ${esc(heure(n.created_at))}</span>`;
  else {
    const tokens = m.tokens && typeof m.tokens === "object" ? `${m.tokens.input ?? "?"} / ${m.tokens.output ?? "?"} jetons` : "jetons : non disponible";
    const cout = m.cost === "non disponible" || m.cost === undefined ? "coût : non disponible" : `coût : ${m.cost}`;
    tete = `${puce(n.status === "OK" ? "p-humain" : n.status === "REJETEE" ? "p-attention" : "p-erreur",
      n.status === "OK" ? "Note Pi · aide à relire" : n.status === "REJETEE" ? "Note Pi rejetée" : "Appel Pi en échec")}
      <span>${m.mode === "WORKFLOWS" ? `run workflows · tour ${esc(m.tour ?? 1)} · ${esc(m.model || "modèle non disponible")}</span>` : `${esc(m.model || "modèle non disponible")} · ${esc(m.duration_s ?? "?")} s · ${esc(m.launches ?? 0)} lancement(s)${m.internal_retries ? ` · ${m.internal_retries} relance(s) interne(s)` : ""} · ${esc(tokens)} · ${esc(cout)}</span>`}`;
  }
  let corps = "";
  if (n.errors && n.errors.length && n.mode === "PI") corps += `<ul>${n.errors.map((e) => `<li>${esc(e)}</li>`).join("")}</ul>`;
  if (n.mode === "PI" && n.status !== "OK") {
    corps += `<p class="note-bas">Le résultat des règles reste la référence. Vous pouvez demander l’explication par règles.</p>`;
    if (c) corps += `<details><summary>Voir la réponse rejetée</summary><pre>${esc(JSON.stringify(c, null, 2))}</pre></details>`;
  } else if (c) {
    corps += `<p>${esc(c.explanation)}</p><p><b>Prochaine action proposée :</b> ${esc(c.proposed_next_action)}</p>
      <div>${(c.evidence_refs || []).map((e) => `<span class="tag">${esc(e)}</span>`).join("")}</div>
      ${c.limitations && c.limitations.length ? `<ul>${c.limitations.map((l) => `<li>${esc(l)}</li>`).join("")}</ul>` : ""}
      ${c.draft_request ? `<div class="brouillon"><b>Brouillon de demande · aucun message n’est envoyé</b><br>${esc(c.draft_request)}</div>` : ""}`;
  }
  corps += (n.jugements || []).map(rendreJugement).join("");
  return `<div class="note-carte ${n.mode === "PI" ? "pi" : "regles"}"><div class="entete-note">${tete}</div>${corps}</div>`;
}

function rendreJugement(j) {
  const oui = j.reponses.filter((r) => r.reponse === "oui").length;
  return `<div class="juge"><div class="entete-note">${puce(j.passe ? "p-ok" : "p-attention", `Juge · ${oui}/${j.reponses.length} · ${j.passe ? "note retenue" : "à réécrire"}`)}
    <span>tour ${esc(j.tour)} · ${esc((j.meta && j.meta.model) || "modèle non disponible")} · ${esc(heure(j.created_at))}</span></div>
    <ul>${j.reponses.map((r) => `<li>${r.reponse === "oui" ? "✓" : "✗"} <b>${esc(r.critere)}</b> · ${esc(r.raison)}</li>`).join("")}</ul>
    <p class="note-bas">Avis d’un autre agent : il ne change ni la note, ni le statut, ni les montants.</p></div>`;
}

function rendreRevue(d, courante, ancienne) {
  let html = `<div class="section"><h3>Revue humaine</h3>`;
  if (!ancienne && d.decisions_possibles.length) {
    const choix = d.decisions_possibles.map((x, i) => `<label><input type="radio" name="action" value="${esc(x.action)}" ${i === 0 ? "checked" : ""}> ${esc(x.libelle)}</label>`).join("");
    html += `<form class="formulaire" data-form="decision" data-dossier="${esc(d.case.case_id)}">
      <div class="choix">${choix}</div>
      <label>Votre nom<input type="text" name="auteur" value="${esc(auteurMemo())}" required></label>
      <label>Commentaire (obligatoire pour accepter un écart)<textarea name="commentaire"></textarea></label>
      <button type="submit" class="principal" id="bouton-decision">Enregistrer la demande</button>
      <p class="note-bas">La décision porte sur l’analyse ${esc(courante.analysis_id)}. Elle ne modifie pas le résultat calculé et n’autorise aucun paiement.</p>
    </form>`;
  } else if (!ancienne) {
    html += `<p class="note-bas">Aucune décision possible sur cette analyse.</p>`;
  }
  const revues = (d.reviews || []).slice().reverse();
  if (revues.length) {
    html += `<ul class="historique-revue">${revues.map((r) => `<li><b>${esc(r.author)}</b> · ${esc(date(r.created_at))} · analyse ${esc(r.analysis_id)}<br>
      ${esc({ DEMANDER_PIECE: "Demande de pièce ou de correction", ACCEPTER_ECART: "Écart accepté", REVUE_SANS_ECART: "Revue sans écart" }[r.action] || r.action)}${r.comment ? ` : « ${esc(r.comment)} »` : ""}
      ${r.draft_request ? `<div class="brouillon note-carte"><b>Brouillon · aucun message envoyé</b><br>${esc(r.draft_request)}</div>` : ""}</li>`).join("")}</ul>`;
  } else {
    html += `<p class="note-bas">Aucune décision enregistrée.</p>`;
  }
  return html + `</div>`;
}

/* ── Journal ── */
// « workflows note-ia » → pastille workflows + commande, « app lancer-controles » → page web + route
function lancePar(source) {
  const [par, route = ""] = String(source || "").split(" ");
  const lib = { workflows: "workflows", app: "page web", terminal: "terminal" }[par];
  return lib ? `<span class="pil pil-${par}" title="${esc(source)}">${lib}</span>` : `<small>non enregistré</small>`;
}

function rendreJournal() {
  const j = S.journal;
  if (!j) { $("#vue-journal").innerHTML = `<div class="vide">Chargement…</div>`; return; }
  const f = S.filtres;
  const evts = j.evenements.filter((e) => (!f.fonction || e.function_id === f.fonction) && (!f.mode || e.mode === f.mode));
  const optionsDossiers = S.etat.dossiers.map((d) => `<option value="${esc(d.case_id)}" ${f.dossier === d.case_id ? "selected" : ""}>${esc(d.case_id)}</option>`).join("");
  const optionsFonctions = S.etat.fonctions.map((x) => `<option value="${esc(x.id)}" ${f.fonction === x.id ? "selected" : ""}>${esc(x.nom)}</option>`).join("");
  $("#vue-journal").innerHTML = `
    <div class="filtres">
      <label>Dossier<select data-filtre="dossier"><option value="">Tous</option>${optionsDossiers}</select></label>
      <label>Fonction<select data-filtre="fonction"><option value="">Toutes</option>${optionsFonctions}</select></label>
      <label>Mode<select data-filtre="mode"><option value="">Tous</option>${Object.entries(LIB.mode).map(([k, v]) => `<option value="${k}" ${f.mode === k ? "selected" : ""}>${esc(v)}</option>`).join("")}</select></label>
      <a class="bouton" href="/api/export/lot">Exporter le lot (JSON)</a>
      ${f.dossier ? `<a class="bouton" href="/api/export/dossier/${encodeURIComponent(f.dossier)}">Exporter ${esc(f.dossier)}</a>` : ""}
    </div>
    <table class="journal"><thead><tr><th>Date</th><th>Dossier</th><th>Version</th><th>Fonction</th><th>Acteur</th><th>Action</th><th>État</th><th>Détail</th><th>Mode</th><th>Références</th></tr></thead>
    <tbody>${evts.map((e) => `<tr>
      <td>${esc(date(e.at))}</td><td>${esc(e.case_id || "lot")}</td><td>${e.analysis_version ? "v" + e.analysis_version : ""}</td>
      <td>${esc(e.fonction)}</td><td>${esc(e.actor.replace("humain:", "humain · "))}</td><td>${esc(e.action)}</td>
      <td>${puce(CLASSE_EVT[e.status] || "p-neutre", LIB.evt[e.status] || e.status)}</td>
      <td class="detail-evt">${esc(e.detail)}${e.duration_ms !== null && e.duration_ms !== undefined ? ` <small>(${String(e.duration_ms).replace(".", ",")} ms)</small>` : ""}</td>
      <td>${esc(LIB.mode[e.mode] || e.mode)}<br>${lancePar(e.source)}</td>
      <td>${(e.refs || []).map((r) => `<span class="tag">${esc(r)}</span>`).join("")}</td></tr>`).join("") || `<tr><td colspan="10">Aucun événement.</td></tr>`}
    </tbody></table>
    <details class="section"><summary>Vue technique · appels Pi (${j.appels_pi.length})</summary>
      ${j.appels_pi.length ? `<table><thead><tr><th>Date</th><th>Dossier</th><th>Statut</th><th>Version Pi</th><th>Modèle</th><th>Durée</th><th>Lancements</th><th>Relances internes</th><th>Jetons</th><th>Coût</th><th>Erreurs</th></tr></thead><tbody>
      ${j.appels_pi.map((p) => `<tr><td>${esc(date(p.created_at))}</td><td>${esc(p.case_id)}</td><td>${esc(p.status)}</td><td>${esc(p.meta.pi_version || "non disponible")}</td>
        <td>${esc(p.meta.model || "non disponible")}</td><td>${esc(p.meta.duration_s ?? "")} s</td><td>${esc(p.meta.launches ?? "")}</td><td>${esc(p.meta.internal_retries ?? "non disponible")}</td>
        <td>${esc(typeof p.meta.tokens === "object" ? JSON.stringify(p.meta.tokens) : (p.meta.tokens || "non disponible"))}</td><td>${esc(p.meta.cost ?? "non disponible")}</td>
        <td>${esc((p.errors || []).join(" ; "))}</td></tr>`).join("")}</tbody></table>` : `<p class="note-bas">Aucun appel Pi réel n’a été effectué.</p>`}
    </details>`;
}

/* ── Événements ── */
document.addEventListener("click", async (ev) => {
  const t = ev.target.closest("button, a, tr, article");
  if (!t) return;
  if (t.matches(".onglets button")) { S.vue = t.dataset.vue; await rafraichir(); return; }
  if (t.dataset.mode && t.closest(".segment")) {
    const mode = t.dataset.mode;
    await action(null, async () => { await api("/api/mode", { mode }); S.piOuvert = mode === "PI"; });
    return;
  }
  if (t.id === "ouvrir-pi") { ev.preventDefault(); S.piOuvert = !S.piOuvert; rendre(); return; }
  if (t.id === "verifier-pi") {
    await action(t, async () => {
      await enregistrerConfigPi();
      const r = await api("/api/pi/verifier", {});
      toast(r.detection.disponible ? `Pi trouvé${r.detection.version ? " · " + r.detection.version : ""}` : `Pi indisponible : ${r.detection.erreur}`, !r.detection.disponible);
    });
    return;
  }
  if (t.matches("tr[data-dossier]")) { await ouvrirDossier(t.dataset.dossier); return; }
  if (t.matches("article[data-fonction]")) { S.filtres = { dossier: "", fonction: t.dataset.fonction, mode: "" }; S.vue = "journal"; await rafraichir(); return; }
  if (t.dataset.version) { S.version = Number(t.dataset.version); rendre(); return; }
  const act = t.dataset.action;
  if (!act) return;
  if (act === "charger") return action(t, async () => {
    const b = (await api("/api/charger-jeu", {})).bilan;
    toast(b.dossiers_crees.length ? `${b.dossiers_crees.length} dossier(s) créé(s) · ${b.nouveaux} pièce(s) reçue(s)` : `Jeu déjà chargé : ${b.identiques} pièce(s) identique(s), aucun doublon`);
  });
  if (act === "controler") return action(t, async () => {
    const b = (await api("/api/lancer-controles", {})).bilan, c = b.compteurs;
    toast(`${b.analyses.length} analyse(s) · ${b.inchanges.length} inchangée(s) · ${c.sans_ecart} sans écart, ${c.a_examiner_ou_completer} à examiner ou compléter`);
  });
  if (act === "complement") return action(t, async () => {
    const b = (await api("/api/complement-f005", {})).bilan;
    toast(b.nouveaux.length ? `${b.nouveaux.join(" et ")} ajoutées · association à confirmer dans DOS-F005` : "Pièces F005 déjà reçues");
    S.vue = "dossiers"; S.dossier = "DOS-F005"; S.version = null;
  });
  if (act === "reimporter") return action(t, async () => {
    const b = (await api("/api/reimporter", { document_id: "F001" })).bilan;
    toast(b.reimports.length ? "F001 déjà reçue : rattachée à son dossier, aucun dossier ni décision en double" : `${b.dossiers_crees.length} dossier(s) créé(s)`);
  });
  if (act === "reprendre") return action(t, async () => {
    const r = await api(`/api/dossiers/${encodeURIComponent(t.dataset.dossier)}/reprendre`, {});
    toast(r.nouvelle_analyse ? `Analyse v${r.nouvelle_analyse.version} créée · ${LIB.resultat[r.nouvelle_analyse.proposed_status] || "bloquée"} · v${r.nouvelle_analyse.version - 1} conservée` : r.message);
    S.version = null;
  });
  if (act === "expliquer") return action(t, async () => {
    const r = await api(`/api/dossiers/${encodeURIComponent(S.dossier)}/expliquer`, { mode: t.dataset.mode });
    toast(r.pi ? "Appel Pi lancé : l’état se met à jour tout seul" : "Explication par règles ajoutée");
  });
  if (act === "reinitialiser") {
    if (!confirm("Effacer toute la base de démonstration (dossiers, décisions, historique) ?")) return;
    return action(t, async () => { await api("/api/reinitialiser", { confirmation: "REINITIALISER" }); S.dossier = null; S.detail = null; toast("Base de démonstration remise à zéro"); });
  }
});

document.addEventListener("change", async (ev) => {
  const t = ev.target;
  if (t.dataset && t.dataset.filtre) { S.filtres[t.dataset.filtre] = t.value; await rafraichir(); }
  if (t.name === "action" && t.closest("form[data-form=decision]")) {
    $("#bouton-decision").textContent = t.value === "DEMANDER_PIECE" ? "Enregistrer la demande" : "Enregistrer la décision";
  }
});

document.addEventListener("submit", async (ev) => {
  const f = ev.target;
  ev.preventDefault();
  const bouton = f.querySelector("button[type=submit]");
  const donnees = Object.fromEntries(new FormData(f).entries());
  if (donnees.auteur !== undefined) memoAuteur(donnees.auteur.trim());
  if (f.id === "form-pi") return action(bouton, async () => { await enregistrerConfigPi(); toast("Configuration Pi enregistrée"); });
  if (f.dataset.form === "confirmer") return action(bouton, async () => {
    await api(`/api/associations/${encodeURIComponent(f.dataset.association)}/confirmer`, { auteur: donnees.auteur });
    toast("Association confirmée : vous pouvez reprendre le dossier");
  });
  if (f.dataset.form === "decision") return action(bouton, async () => {
    const r = (await api(`/api/dossiers/${encodeURIComponent(f.dataset.dossier)}/decision`, donnees)).decision;
    toast(r.deja_enregistree ? "Décision identique déjà enregistrée : rien n’est dupliqué" : `Décision enregistrée (${r.review_id})`);
  });
});

async function enregistrerConfigPi() {
  const f = $("#form-pi");
  if (!f) return;
  await api("/api/pi/config", Object.fromEntries(new FormData(f).entries()));
}

async function ouvrirDossier(caseId) {
  S.dossier = caseId; S.version = null; S.vue = "dossiers";
  await rafraichir();
  const el = $("#detail");
  if (el) el.scrollIntoView({ behavior: "smooth", block: "start" });
}

rafraichir();
