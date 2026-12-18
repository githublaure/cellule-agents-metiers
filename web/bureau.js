"use strict";
/* Le bureau : la cellule dessinée en pixel art et animée par le journal de l’app (/api/bureau).
   Chaque événement du journal devient un geste : le dossier passe de main en main et une bulle dit ce qui s’est passé.
   Rien n’est inventé ici : sans événement, le bureau attend. */
(function (global) {
  /* ── 1. Lecture des événements (logique pure, testée par tests/test_bureau.mjs) ── */
  const PERSO = { orchestrateur: "orch", lecture: "f01", referentiel: "f02", rapprochement: "f03", coherence: "f04",
                  analyse: "f05", validation: "f06", tracabilite: "f07" };
  const ORDRE = ["orch", "f01", "f02", "f03", "f04", "f05", "f06", "f07", "juge", "humain"];
  const ETAPES = ["orch", "f01", "f02", "f03", "f04", "f05", "f06", "f07"];
  const STYLE_STATUT = { OK: "ok", ATTENTION: "alerte", BLOQUE: "erreur", ERREUR: "erreur", EN_ATTENTE: "humain",
                         EN_COURS: "neutre", INFO: "neutre", NON_EXECUTEE: "neutre" };
  const AVANT_LOT = new Set(["Dossier créé", "Nouvelle version de pièce", "Réimport rattaché"]);

  const court = (id) => String(id || "").replace(/^DOS-/, "");
  const nombre = (texte, motif) => { const m = String(texte || "").match(motif); return m ? Number(m[1]) : null; };
  const raccourcir = (t, n) => (t.length > n ? t.slice(0, n - 1) + "…" : t);
  const minuscule = (t) => (t ? t[0].toLowerCase() + t.slice(1) : t);

  /** Le personnage qui fait le geste : la fonction, sauf le juge et l’humain qui ont leur propre place. */
  function qui(e) {
    const a = e.actor || "";
    if (a === "juge") return "juge";
    if (a.startsWith("humain")) return "humain";
    return PERSO[e.function_id] || "orch";
  }

  /** Le texte court de la bulle et sa couleur. */
  function bulle(e) {
    const d = e.detail || "", f = court(e.case_id), s = e.status, style = STYLE_STATUT[s] || "neutre";
    const b = (texte, st = style) => ({ texte, style: st });
    switch (e.action) {
      case "Dossier créé": return b(`${f} ouvert`, "neutre");
      case "Lot reçu": { const n = nombre(d, /(\d+) facture/); return b(n != null ? `lot reçu · ${n} factures` : "lot reçu", "neutre"); }
      case "Réimport": return b("réimport reçu", "neutre");
      case "Contrôles lancés": { const n = nombre(d, /(\d+) dossier/); return b(n != null ? `${n} dossiers à contrôler` : "contrôles lancés", "neutre"); }
      case "Contexte transmis": return b(`${f} v${e.analysis_version || 1} : à vous`, "neutre");
      case "Contrôles terminés": return b("contrôles terminés ✓", "ok");
      case "Compteurs mis à jour": return b("compteurs à jour ✓", "ok");
      case "Analyse enregistrée": return s === "OK" ? b(`v${e.analysis_version || 1} enregistrée ✓`, "ok") : b("blocage tracé", "erreur");
      case "Reprise du dossier": return b(`${f} repris`, "neutre");
      case "Reprise sans nouveauté": return b("rien de nouveau", "neutre");
      case "Réimport rattaché": return b("déjà reçue · rattachée", "neutre");
      case "Base de démonstration remise à zéro": return b("démo remise à zéro", "neutre");
      case "Pièces complémentaires reçues": return b("pièces reçues ✓", "ok");
      case "Nouvelle version de pièce": return b("nouvelle version !", "alerte");
      case "Association proposée": return b("association à confirmer", "humain");
      case "Association confirmée": return b("association confirmée ✓", "humain");
      case "Appel Pi lancé": return b("Pi rédige la note…", "pi");
      case "Réponse Pi":
        return s === "OK" ? b("note de Pi reçue ✓", "ok") : s === "ATTENTION" ? b("note de Pi refusée", "alerte") : b("Pi en erreur", "erreur");
      case "Appel Pi interrompu": return b("appel Pi interrompu", "erreur");
      case "Note jugée": {
        const m = d.match(/(\d+)\/(\d+)/), note = m ? `${m[1]}/${m[2]}` : "note";
        return s === "OK" ? b(`${note} ✓ note retenue`, "ok") : b(`${note} · à réécrire`, "alerte");
      }
      case "Explication par règles": return s === "OK" ? b("note par règles ✓", "ok") : b("note refusée", "erreur");
      case "Dossier prêt pour la revue": return b("prêt pour la revue", "humain");
      case "Dossier bloqué": return b("bloqué · rien d’inventé", "erreur");
      case "Décision humaine":
        if (d.startsWith("Demander")) return b("pièce demandée", "humain");
        if (d.startsWith("Accepter")) return b("écart accepté", "humain");
        return b("revue sans écart ✓", "humain");
      default: break;
    }
    const sauf = s === "NON_EXECUTEE" ? "non exécutée" : null;
    switch (e.function_id) {
      case "lecture": return s === "OK" ? b("pièce lue ✓") : b(sauf || "pièce à revoir !");
      case "referentiel": {
        const m = d.match(/Rattaché à (\S+)/);
        return s === "OK" ? b(m ? `fournisseur ${m[1]} ✓` : "fournisseur ✓") : b(sauf || "fournisseur ?");
      }
      case "rapprochement":
        if (s === "OK") return b("lignes concordantes ✓");
        return b(sauf || (/non retrouvée/i.test(d) ? "commande introuvable !" : "écart détecté !"));
      case "coherence": {
        if (s === "OK") return b("calculs ✓");
        const n = nombre(d, /(\d+) constat/);
        return b(sauf || (n ? `${n} constat${n > 1 ? "s" : ""} !` : "constat !"));
      }
      case "analyse": {
        if (s === "OK") return b("sans écart ✓");
        return b(sauf || minuscule(d.split(" (")[0].split(" · ")[0]) || "à examiner");
      }
      default: return b(raccourcir(minuscule(e.action || ""), 26));
    }
  }

  /** Ce que l’événement change sur le tableau blanc (un post-it par dossier). */
  function suiviTableau(e) {
    if (e.action === "Base de démonstration remise à zéro") return { efface: true };
    if (!e.case_id) return null;
    if (e.action === "Dossier créé") return { dossier: e.case_id, statut: "a_traiter" };
    if (e.action === "Dossier prêt pour la revue") {
      const d = e.detail || "";
      const statut = /sans écart/i.test(d) ? "sans_ecart" : /compléter/i.test(d) ? "a_completer" : "a_examiner";
      return { dossier: e.case_id, statut, revue: false };
    }
    if (e.action === "Dossier bloqué") return { dossier: e.case_id, statut: "bloque" };
    // revue faite, ou pièce demandée : le dossier attend alors un complément
    if (e.action === "Décision humaine") return { dossier: e.case_id, revue: (e.detail || "").startsWith("Demander") ? "piece" : true };
    return { dossier: e.case_id };
  }

  /** « 6 dossier(s), 10 850,00 € HT, 2 sans écart détecté, 4 à examiner ou compléter. » → texte du bilan */
  function lireBilan(d) {
    const n = (m) => nombre(d, m);
    const dossiers = n(/(\d+) dossier/), sans = n(/(\d+) sans écart/), aex = n(/(\d+) à examiner/), bl = n(/(\d+) bloqué/);
    const morceaux = [];
    if (dossiers != null) morceaux.push(`${dossiers} dossier${dossiers > 1 ? "s" : ""}`);
    if (sans != null) morceaux.push(`${sans} sans écart`);
    if (aex != null) morceaux.push(`${aex} à examiner ou compléter`);
    if (bl) morceaux.push(`${bl} bloqué${bl > 1 ? "s" : ""}`);
    return morceaux.join(" · ") || "bilan du lot";
  }

  /** Qui agit : une règle de l’app (code), Pi (l’agent IA) ou un humain. */
  function agit(e) {
    const a = e.actor || "";
    if (e.mode === "PI" || a === "pi" || a === "juge") return "pi";
    if (e.mode === "HUMAIN" || a.startsWith("humain")) return "humain";
    return "code";
  }

  const BOUTONS = { "charger-jeu": "Charger le jeu", "lancer-controles": "Lancer les contrôles", "complement-f005": "Ajouter les pièces F005",
                    reimporter: "Réimporter F001", reinitialiser: "Remise à zéro de la démo", pi: "Expliquer cet écart » en mode « Pi réel" };

  /** Qui pilote : un bouton de la page web, une étape du run workflows (sh, agent ou input) ou une commande tapée au terminal.
      Vient de la colonne source du journal : « app <route> », « workflows <commande> », « terminal <commande> ». */
  function pilote(e) {
    const [par, route = ""] = String(e.source || "").split(" ");
    if (par === "workflows") {
      if (route === "local-note-ia" || route === "local-jugement")
        return { par, etape: "agent", local: true, texte: route === "local-jugement" ? "Juge · Pi local supervisé" : "Analyse · Pi local supervisé" };
      if (route === "note-ia") return { par, etape: "agent", texte: "agent analyse · session harness où Pi rédige la note, puis cellule_cli.py note-ia" };
      if (route === "jugement") return { par, etape: "agent", texte: "agent juge · session harness où Pi note la note, puis cellule_cli.py jugement" };
      if (route === "decision" || route === "completer") {
        return { par, etape: "input", texte: `input · run en pause dans harness jusqu’à la réponse, puis cellule_cli.py ${route}` };
      }
      return { par, etape: "sh", texte: `sh · python3 cellule_cli.py ${route}` };
    }
    if (par === "terminal") return { par, etape: "commande", texte: `python3 cellule_cli.py ${route}` };
    if (par === "app") {
      let bouton = BOUTONS[route];
      if (/\/decision$/.test(route)) bouton = "Enregistrer la décision";
      else if (/\/reprendre$/.test(route)) bouton = "Reprendre le dossier";
      else if (/\/expliquer$/.test(route)) bouton = "Expliquer cet écart";
      else if (/^associations\//.test(route)) bouton = "Confirmer l’association";
      return { par, etape: "bouton", texte: bouton ? `bouton « ${bouton} »` : "page web" };
    }
    return { par: "inconnu", etape: "", texte: "origine non enregistrée (événement d’avant cette version)" };
  }

  /** « DOS-F002 » → la facture F002, « DOS-F001-2 » → une 2e facture F001 réimportée différente */
  function lireDossier(id) {
    const m = String(id || "").match(/^DOS-([A-Z]+\d+)(?:-(\d+))?$/);
    if (!m) return null;
    return m[2] ? `dossier de la facture ${m[1]} (${m[2]}e version reçue)` : `dossier de la facture ${m[1]}`;
  }

  /** Le geste à jouer pour un événement : qui, quelle bulle, quel dossier passe de main, combien de temps (à vitesse x1). */
  function geste(e) {
    const g = { qui: qui(e), bulle: { ...bulle(e), agit: agit(e) }, agit: agit(e), pilote: pilote(e), dossier: e.case_id || null,
                duree: 1.15, tableau: suiviTableau(e) };
    if (e.action === "Dossier créé") { g.duree = 0.4; g.dossier = null; }
    if (e.action === "Compteurs mis à jour") { g.duree = 5.5; g.bilan = lireBilan(e.detail); }
    if (e.action === "Appel Pi lancé") { g.pi = "debut"; g.duree = 1.5; }
    if (e.action === "Réponse Pi" || e.action === "Appel Pi interrompu") g.pi = "fin";
    if (e.action === "Base de démonstration remise à zéro") g.efface = true;
    if (g.pilote.etape === "agent") g.duree = Math.max(g.duree, 1.7);   // le temps de voir workflows → harness → Pi
    if (!e.case_id && !g.bilan && e.action !== "Dossier créé") g.duree = 1.4;
    return g;
  }

  /** Indice du début du dernier lot : les dossiers créés juste avant le dernier « Lot reçu ». */
  function debutDernierLot(evenements) {
    let i = -1;
    for (let k = evenements.length - 1; k >= 0; k--) if (evenements[k].action === "Lot reçu") { i = k; break; }
    if (i < 0) {
      for (let k = evenements.length - 1; k >= 0; k--) if (evenements[k].action === "Base de démonstration remise à zéro") return k + 1;
      return 0;
    }
    while (i > 0 && AVANT_LOT.has(evenements[i - 1].action)) i--;
    return i;
  }

  const LOGIQUE = { qui, bulle, agit, pilote, lireDossier, suiviTableau, lireBilan, geste, debutDernierLot, court, ORDRE, ETAPES };
  if (typeof module === "object" && module.exports) { module.exports = LOGIQUE; return; }

  /* ── 2. Le dessin ── */
  const K = 3, VITESSE_MARCHE = 380, VOL = 0.5;      // pixels par seconde, durée d’un passage de dossier
  const POLICE = '"Segoe UI", system-ui, -apple-system, "Helvetica Neue", Arial, sans-serif';
  const STYLES = { neutre: ["#ffffff", "#13304a"], ok: ["#e6f5f4", "#0b5e61"], alerte: ["#fdf1dc", "#8a5a00"],
                   erreur: ["#fdeceb", "#a11d1d"], humain: ["#13304a", "#ffffff"], pi: ["#eeeefb", "#3e3e93"] };
  const POSTIT = { a_traiter: ["#d5dadf", "#55606b", "…"], sans_ecart: ["#2bb3b1", "#ffffff", "✓"], a_examiner: ["#e9c46a", "#5c3d00", "!"],
                   a_completer: ["#6c9bd2", "#ffffff", "+"], bloque: ["#e07a5f", "#ffffff", "×"] };
  const AGIT = { code: ["#6b7480", "code"], pi: ["#5b4fc7", "Pi"], humain: ["#13304a", "humain"] };
  const PILOTE = { workflows: ["#0f8a8a", "workflows"], app: ["#2e5b87", "page web"], terminal: ["#55606b", "terminal"], inconnu: ["#55606b", "origine ?"] };
  const QUI_AGIT = { code: "une règle de l’app, sans IA", pi: "Pi, l’agent IA, rédige ou juge la note", humain: "le contrôleur humain décide" };
  const ENTREE = { f03: 0, f02: 0.3, f01: 0.6, juge: 0.9, f05: 1.2, f04: 1.5, humain: 1.8, f07: 2.1, f06: 2.4, orch: 2.7 };
  const NUM = { orch: "", f01: "01", f02: "02", f03: "03", f04: "04", f05: "05", f06: "06", f07: "07", juge: "05", humain: "06" };
  const LIB_STATUT = { OK: "Terminé", ATTENTION: "Constat à examiner", BLOQUE: "Bloqué", ERREUR: "Erreur", EN_ATTENTE: "En attente d’une action humaine",
                       EN_COURS: "En cours", NON_EXECUTEE: "Non exécutée", INFO: "Information" };
  const PUCE_STATUT = { OK: "p-ok", ATTENTION: "p-attention", BLOQUE: "p-erreur", ERREUR: "p-erreur", EN_ATTENTE: "p-humain", EN_COURS: "p-cours", NON_EXECUTEE: "p-neutre", INFO: "p-neutre" };
  const FICHES = {
    orch: ["Code", "Décide de l’ordre des étapes, transmet le contexte et suspend le dossier quand une pièce manque"],
    f01: ["Code", "Valide le JSON, identifie les pièces et les champs nécessaires"],
    f02: ["Code", "Rattache la facture au fournisseur connu"],
    f03: ["Code", "Relie facture, commande, réception et lignes"],
    f04: ["Code", "Vérifie arithmétique, devise, quantités et historique"],
    f05: ["Règles ou Pi", "Explique les constats avec les preuves et propose la prochaine action"],
    juge: ["Pi · juge", "Note l’explication de Pi sur 5 critères · sous 4 sur 5 elle est réécrite"],
    f06: ["Humain et code", "Recueille l’action et le commentaire du contrôleur"],
    f07: ["Code", "Conserve versions, événements et compteurs"],
    humain: ["Humain", "Décide pour chaque dossier · demander une pièce, accepter l’écart ou valider"],
  };
  const ID_PERSO = Object.fromEntries(Object.entries(PERSO).map(([id, nom]) => [nom, id]));
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const lisse = (x) => Math.max(0, Math.min(1, x));
  const doux = (s) => (s < 0.5 ? 2 * s * s : 1 - (-2 * s + 2) ** 2 / 2);
  const reduit = typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;

  let M = null, IMG = {}, chargement = null;
  let racine = null, toile = null, ctx = null, visible = false, raf = 0, avant = 0;
  let horloge = 0, vitesse = 1, pause = false, entreeFaite = false;
  let dernierPk = 0, sondage = 0, sondageEnCours = false, connu = false, cache = false;
  let mode = "direct", relecture = { total: 0, fait: 0 };
  let file = [], encours = null;
  const etat = { persos: {}, jetons: {}, bulles: {}, postits: new Map(), etapes: {}, derniers: {}, courant: null,
                 actif: null, pi: false, bilan: null, reunion: false, selection: null, missions: {} };

  /* Positions : le manifeste donne les places en unités du dessin (640x360), on travaille en pixels 1920x1080 */
  const px = ([x, y]) => ({ x: x * K, y: y * K });
  const place = (nom) => px(M.personnages[nom].place);
  const taille = (nom) => M.personnages[nom];

  function chargerImages() {
    if (chargement) return chargement;
    chargement = fetch("/bureau/bureau.json").then((r) => r.json()).then((m) => {
      M = m;
      const noms = [m.fond, ...m.calques.map((c) => c.image), ...Object.values(m.personnages).map((p) => p.image)];
      return Promise.all(noms.map((n) => new Promise((ok, ko) => {
        const im = new Image();
        im.onload = () => { IMG[n] = im; ok(); };
        im.onerror = () => ko(new Error(`Image du bureau introuvable : ${n}`));
        im.src = `/bureau/${n}`;
      })));
    });
    return chargement;
  }

  function initPersos(depuisLaPorte) {
    for (const nom of ORDRE) {
      const p = place(nom);
      etat.persos[nom] = { x: p.x, y: p.y, chemin: null, t0: 0, cache: false };
      if (depuisLaPorte) {
        const porte = px(M.porte);
        etat.persos[nom] = { x: porte.x, y: porte.y, chemin: cheminEntree(nom), t0: horloge + ENTREE[nom], cache: true };
      }
    }
  }

  function cheminEntree(nom) {
    const porte = px(M.porte), p = place(nom), [gauche] = M.allees.map((a) => a * K);
    if (nom === "orch") return [porte, { x: porte.x, y: 88 * K }, { x: M.sortie_bureau[0] * K, y: 88 * K }, px(M.sortie_bureau), p];
    if (p.y < 130 * K) return [porte, { x: porte.x, y: p.y }, p];
    return [porte, { x: porte.x, y: 86 * K }, { x: gauche, y: 92 * K }, { x: gauche, y: p.y }, p];
  }

  function cheminReunion(nom, i) {
    const p = place(nom), devant = M.devant * K;
    if (nom === "orch") return [p, px(M.sortie_bureau), { x: M.sortie_bureau[0] * K, y: devant - 6 * K }, { x: 540 * K, y: devant - 6 * K }];
    const allee = (p.x <= 300 * K ? M.allees[0] : M.allees[1]) * K;
    const cible = { x: (166 + i * 38) * K, y: devant };
    return [p, { x: allee, y: p.y }, { x: allee, y: devant }, cible];
  }

  function cheminBilan() {
    return [place("orch"), px(M.sortie_bureau), { x: M.sortie_bureau[0] * K, y: M.bilan[1] * K }, px(M.bilan)];
  }

  function marcher(nom, chemin, delai = 0) {
    const p = etat.persos[nom];
    p.chemin = chemin; p.t0 = horloge + delai; p.cache = false;
  }

  function longueur(ch) { let l = 0; for (let i = 1; i < ch.length; i++) l += Math.hypot(ch[i].x - ch[i - 1].x, ch[i].y - ch[i - 1].y); return l; }

  function avancer(p) {
    if (!p.chemin) return false;
    const d = (horloge - p.t0) * VITESSE_MARCHE;
    if (d < 0) return false;
    p.cache = false;
    let reste = d;
    for (let i = 1; i < p.chemin.length; i++) {
      const a = p.chemin[i - 1], b = p.chemin[i], seg = Math.hypot(b.x - a.x, b.y - a.y);
      if (reste <= seg) { const t = seg ? reste / seg : 1; p.x = a.x + (b.x - a.x) * t; p.y = a.y + (b.y - a.y) * t; return true; }
      reste -= seg;
    }
    const fin = p.chemin[p.chemin.length - 1];
    p.x = fin.x; p.y = fin.y; p.chemin = null;
    return false;
  }

  const enMarche = () => ORDRE.some((n) => etat.persos[n].chemin);
  const main = (nom) => { const p = etat.persos[nom], t = taille(nom); return { x: p.x - 40, y: p.y - t.h + 0.52 * t.h }; };

  /* ── Tableau blanc : un post-it par dossier ── */
  function postits() {
    const [x0, y0, x1] = M.tableau, liste = [...etat.postits.keys()], n = liste.length;
    if (!n) return [];
    const marge = 14, ecart = 8, l = Math.min(70, (x1 - x0 - 2 * marge - ecart * (n - 1)) / n);
    const total = n * l + (n - 1) * ecart, depart = x0 + (x1 - x0 - total) / 2;
    return liste.map((dossier, i) => ({ dossier, x: depart + i * (l + ecart), y: y0 + 18, l, h: 66 }));
  }
  function centrePostit(dossier) {
    const p = postits().find((q) => q.dossier === dossier);
    return p ? { x: p.x + p.l / 2, y: p.y + p.h / 2 } : main("orch");
  }

  /* ── Appliquer un événement à l’état (sans animation pour l’historique, avec pour le direct) ── */
  function appliquer(e, g) {
    const t = g.tableau;
    if (g.efface) {
      etat.postits.clear(); etat.etapes = {}; etat.derniers = {}; etat.jetons = {}; etat.courant = null; etat.pi = false;
      etat.pilote = null; etat.dernier = null;
    } else if (t) {
      const p = etat.postits.get(t.dossier) || { statut: "a_traiter", revue: false, pop: -9 };
      if (t.statut) p.statut = t.statut;
      if (t.revue !== undefined) p.revue = t.revue;
      if (!etat.postits.has(t.dossier)) p.pop = horloge;
      etat.postits.set(t.dossier, p);
    }
    if (e.case_id && !g.efface) {
      let s = etat.etapes[e.case_id];
      if (!s || (e.action === "Contexte transmis" && e.analysis_version !== s.version)) {
        s = etat.etapes[e.case_id] = { version: e.analysis_version || (s && s.version) || null, statuts: {}, notes: {}, agit: {} };
      }
      if (e.action === "Contexte transmis") s.statuts = { orch: "EN_COURS" };
      const etape = g.qui === "juge" ? "f05" : g.qui === "humain" ? "f06" : g.qui;
      if (e.action !== "Dossier créé") s.statuts[etape] = e.status;
      if (e.action === "Contexte transmis") s.agit = {};
      if (g.agit !== "code") s.agit[etape] = g.agit;
      if (g.qui === "juge" || e.actor === "pi") s.notes.f05 = g.bulle.texte.replace(" note retenue", "");
      if (g.qui === "humain") s.notes.f06 = g.bulle.texte;
      if (e.action === "Analyse enregistrée" && s.statuts.orch === "EN_COURS") s.statuts.orch = "OK";
      etat.courant = e.case_id;
    }
    if (g.pilote.par !== "inconnu" || !etat.pilote) etat.pilote = g.pilote;
    etat.dernier = e;
    if (g.pi === "debut") etat.pi = true;
    if (g.pi === "fin") etat.pi = false;
    etat.derniers[g.qui] = e;
  }

  function jouer(e) {
    const g = geste(e);
    const fin = horloge + g.duree;
    encours = { e, g, fin, debut: horloge };
    etat.actif = g.qui;
    for (const b of Object.values(etat.bulles)) b.fin = Math.min(b.fin, horloge + 0.3);
    etat.bulles[g.qui] = { ...g.bulle, t0: horloge, fin: Infinity };
    // le dossier passe dans les mains de la fonction, les autres dossiers retournent au tableau
    for (const [dossier, j] of Object.entries(etat.jetons)) {
      if (j.vers !== "tableau" && dossier !== g.dossier) envoyer(dossier, "tableau");
    }
    if (g.dossier) envoyer(g.dossier, g.qui);
    if (g.bilan && !etat.reunion) {
      const aller = cheminBilan();
      marcher("orch", aller);
      etat.bilan = { texte: g.bilan, t0: horloge + longueur(aller) / VITESSE_MARCHE, fin: fin };
      encours.retour = true;
    } else if (g.bilan) {
      etat.bilan = { texte: g.bilan, t0: horloge, fin };
    }
    appliquer(e, g);
    if (g.tableau && g.tableau.statut === "a_traiter") etat.postits.get(g.tableau.dossier).pop = horloge;
    afficherLegende(e, g);
    afficherEtapes();
    afficherFiches();
  }

  function envoyer(dossier, vers) {
    const j = etat.jetons[dossier];
    if ((j && j.vers === vers) || (!j && vers === "tableau")) return;
    etat.jetons[dossier] = { de: j ? positionJeton(dossier) : centrePostit(dossier), vers, t0: horloge };
  }

  function positionJeton(dossier) {
    const j = etat.jetons[dossier];
    if (!j) return null;
    const cible = j.vers === "tableau" ? centrePostit(dossier) : main(j.vers);
    const s = lisse((horloge - j.t0) / VOL);
    if (s >= 1) return cible;
    const u = doux(s);
    return { x: j.de.x + (cible.x - j.de.x) * u, y: j.de.y + (cible.y - j.de.y) * u - Math.sin(Math.PI * u) * 70, vol: true };
  }

  /* ── Boucle ── */
  function vitesseEffective() {
    if (mode === "direct" && file.length > 8) return vitesse * Math.min(5, file.length / 5);
    return vitesse;
  }

  function tic(maintenant) {
    raf = 0;
    if (!visible) return;
    const dt = Math.min(0.1, (maintenant - (avant || maintenant)) / 1000);
    avant = maintenant;
    if (!pause) horloge += dt * vitesseEffective();
    for (const nom of ORDRE) avancer(etat.persos[nom]);
    if (!pause) {
      if (encours && horloge >= encours.fin) {
        const o = etat.persos.orch;
        if (encours.retour && !etat.reunion) marcher("orch", [{ x: o.x, y: o.y }, ...cheminBilan().reverse().slice(1)]);
        if (encours.g.bilan) etat.bilan = null;
        encours = null;
      }
      if (!entreeFaite && !enMarche()) entreeFaite = true;
      if (!encours && file.length && entreeFaite) {
        jouer(file.shift());
        if (mode === "relecture") { relecture.fait++; if (!file.length) mode = "direct"; }
        afficherBarre();
      }
      if (!encours && !file.length && etat.actif && horloge > 0) {
        // file vide : la dernière bulle reste affichée, la plaque redevient normale
        etat.actif = null;
        afficherBarre();
      }
    }
    dessiner();
    raf = requestAnimationFrame(tic);
  }

  /* ── Dessin d’une image ── */
  function rrect(x, y, l, h, r) { ctx.beginPath(); ctx.roundRect(x, y, l, h, r); }

  function dessiner() {
    ctx.drawImage(IMG[M.fond], 0, 0);
    dessinerTableau();
    dessinerHarness();
    dessinerConsole();
    const elements = M.calques.map((c) => ({ z: c.z, c }));
    for (const nom of ORDRE) {
      const p = etat.persos[nom];
      if (!p.cache) elements.push({ z: p.y / K + (p.chemin ? 0 : 0.5), nom });
    }
    elements.sort((a, b) => a.z - b.z);
    for (const el of elements) {
      if (el.c) ctx.drawImage(IMG[el.c.image], el.c.x, el.c.y);
      else dessinerPerso(el.nom);
    }
    for (const nom of ORDRE) dessinerPlaque(nom);
    dessinerWorkflows();
    dessinerPiDessus();
    dessinerAttente();
    for (const [nom, b] of Object.entries(etat.bulles)) {
      if (horloge > b.fin + 0.3) { delete etat.bulles[nom]; continue; }
      dessinerBulle(nom, b);
    }
    for (const dossier of Object.keys(etat.jetons)) {
      const pos = positionJeton(dossier), j = etat.jetons[dossier];
      if (j.vers === "tableau" && !pos.vol) continue;
      dessinerJeton(pos.x, pos.y, court(dossier));
    }
    if (etat.bilan && horloge >= etat.bilan.t0) dessinerBilan();
    if (connu && !etat.postits.size && !file.length && !encours && !enMarche()) dessinerAttenteLot();
  }

  function dessinerPerso(nom) {
    const p = etat.persos[nom], t = taille(nom);
    let rebond = 0;
    if (!reduit) {
      if (p.chemin) rebond = Math.floor(horloge * 8) % 2 ? -4 : 0;
      else if (etat.actif === nom && encours) rebond = Math.floor(horloge * 5) % 2 ? -3 : 0;
      else if (Math.sin(horloge * 2.1 + nom.charCodeAt(nom.length - 1)) > 0.93) rebond = -2;
    }
    const x = Math.round(p.x - t.l / 2), y = Math.round(p.y - t.h + rebond);
    if (piActif(nom)) {
      const pulse = reduit ? 1 : 0.75 + 0.25 * Math.sin(horloge * 6), cy = p.y - t.h * 0.5;
      const halo = ctx.createRadialGradient(p.x, cy, 8, p.x, cy, t.h * 0.85);
      halo.addColorStop(0, `rgba(124,108,240,${0.8 * pulse})`); halo.addColorStop(1, "rgba(124,108,240,0)");
      ctx.fillStyle = halo; ctx.fillRect(p.x - t.h, cy - t.h, t.h * 2, t.h * 2);
    }
    if (etat.selection === nom) {
      ctx.fillStyle = "rgba(15,138,138,.35)";
      ctx.beginPath(); ctx.ellipse(p.x, p.y - 4, t.l * 0.62, 12, 0, 0, Math.PI * 2); ctx.fill();
    }
    if (piActif(nom)) {               // contour violet : c’est Pi qui travaille à travers ce personnage
      ctx.save(); ctx.shadowColor = "#7c6cf0"; ctx.shadowBlur = 22;
      ctx.drawImage(IMG[t.image], x, y); ctx.drawImage(IMG[t.image], x, y);
      ctx.restore();
      return;
    }
    ctx.drawImage(IMG[t.image], x, y);
  }

  /** Pi est-il en train d’agir à travers ce personnage ? (geste en cours de mode Pi, ou appel Pi pas encore revenu) */
  function piActif(nom) {
    return (encours && etat.actif === nom && encours.g.agit === "pi") || (etat.pi && nom === "f05");
  }

  /** Au-dessus du personnage qui passe par Pi : l’étiquette « ✦ Pi » et l’ordinateur qui s’allume en violet. */
  function dessinerPiDessus() {
    for (const nom of ORDRE) {
      if (!piActif(nom)) continue;
      const p = etat.persos[nom], t = taille(nom), pl = place(nom), assis = Math.hypot(p.x - pl.x, p.y - pl.y) < 4;
      if (assis && nom !== "orch") {
        const haut = pl.y / K - 10, lx = pl.x - 24, ly = (haut + 3) * K;
        ctx.save(); ctx.globalAlpha = reduit ? 0.8 : 0.55 + 0.35 * Math.sin(horloge * 6);
        ctx.fillStyle = "#7c6cf0"; rrect(lx - 6, ly - 6, 60, 39, 8); ctx.fill();
        ctx.restore();
        ctx.fillStyle = "#e9e5ff"; rrect(lx + 18, ly + 11, 12, 7, 2); ctx.fill();
      }
      ctx.font = `bold 20px ${POLICE}`;
      const texte = "✦ Pi", l = ctx.measureText(texte).width, y = p.y - t.h - 16;
      ctx.fillStyle = "#5b4fc7"; ctx.strokeStyle = "#ffffff"; ctx.lineWidth = 2;
      rrect(p.x - l / 2 - 12, y - 15, l + 24, 30, 15); ctx.fill(); ctx.stroke();
      ctx.fillStyle = "#ffffff"; ctx.textAlign = "center"; ctx.textBaseline = "middle"; ctx.fillText(texte, p.x, y + 1);
    }
  }

  /** L’écran de l’orchestratrice : ">_" quand c’est le run workflows (ou une commande au terminal) qui enchaîne les étapes. */
  function ecranOrch() {
    const c = M.calques.find((q) => q.image === "bureau-orchestratrice.png");
    return { x: c.x + 18, y: c.y, l: 72, h: 54 };
  }

  /** Pendant un run workflows, l’armoire devient le host harness : il garde le run en vie et ouvre une session par agent Pi. */
  function dessinerHarness() {
    if (!etat.pilote || etat.pilote.par !== "workflows" || !M.harness) return;
    const [x0, y0, x1, y1] = M.harness, etape = encours && encours.g.pilote.par === "workflows" ? encours.g.pilote.etape : "";
    const bx0 = x0 - 6, by0 = y0 - 14, bx1 = x1 + 6, by1 = y1 + 6;
    ctx.fillStyle = "#23272e"; ctx.strokeStyle = "#14171b"; ctx.lineWidth = 3;
    ctx.fillRect(bx0, by0, bx1 - bx0, by1 - by0); ctx.strokeRect(bx0, by0, bx1 - bx0, by1 - by0);
    // écran d’état en haut : run, Pi (session ouverte) ou pause (attend une réponse humaine)
    const [mot, couleur] = etape === "agent" ? ["Pi", "#9d8cff"] : etape === "input" ? ["pause", "#f2c14e"] : ["run", "#3ddc84"];
    ctx.fillStyle = "#0e1114"; ctx.fillRect(bx0 + 8, by0 + 8, bx1 - bx0 - 16, 30);
    ctx.fillStyle = couleur; ctx.font = `bold 19px ui-monospace, "Cascadia Mono", Consolas, monospace`;
    ctx.textAlign = "center"; ctx.textBaseline = "middle"; ctx.fillText(mot, (bx0 + bx1) / 2, by0 + 24);
    for (let i = 0; i < 4; i++) {
      const uy = by0 + 48 + i * 34;
      ctx.fillStyle = "#2f353d"; ctx.fillRect(bx0 + 8, uy, bx1 - bx0 - 16, 26);
      ctx.fillStyle = "#4a515b";
      for (let v = 0; v < 3; v++) ctx.fillRect(bx0 + 46, uy + 6 + v * 6, bx1 - bx0 - 62, 2);
      for (let k = 0; k < 3; k++) {
        const allume = reduit || Math.floor(horloge * 4 + i * 1.7 + k * 0.9) % 3 !== 0;
        ctx.fillStyle = etape === "agent" && i === 1 ? "#9d8cff" : allume ? "#3ddc84" : "#1d4a30";
        ctx.fillRect(bx0 + 14 + k * 10, uy + 10, 6, 6);
      }
    }
    ctx.font = `bold 20px ${POLICE}`;
    const texte = "host harness", l = ctx.measureText(texte).width, cx = Math.min((bx0 + bx1) / 2, 1845 - l / 2);
    ctx.fillStyle = "#3b3f6b"; rrect(cx - l / 2 - 11, by1 + 10, l + 22, 30, 9); ctx.fill();
    ctx.fillStyle = "#ffffff"; ctx.fillText(texte, cx, by1 + 26);
  }

  function dessinerWorkflows() {
    const pil = etat.pilote;
    if (!pil || (pil.par !== "workflows" && pil.par !== "terminal")) return;
    const e = ecranOrch(), couleur = pil.par === "workflows" ? "#5fe0d8" : "#c9d1d9";
    ctx.fillStyle = "#0b2a2c"; ctx.fillRect(e.x + 4, e.y + 4, e.l - 8, e.h - 14);
    ctx.fillStyle = couleur; ctx.font = `bold 22px ui-monospace, "Cascadia Mono", Consolas, monospace`;
    ctx.textAlign = "left"; ctx.textBaseline = "middle";
    ctx.fillText(Math.floor(horloge * 2) % 2 || reduit ? ">_" : ">", e.x + 12, e.y + e.h / 2 - 4);
    // l’ordre part de l’écran vers la fonction qui agit
    if (!encours || encours.g.pilote.par !== pil.par || encours.g.qui === "orch") return;
    const dt = horloge - encours.debut;
    if (dt > 1.7) return;
    const cible = etat.persos[encours.g.qui], tc = taille(encours.g.qui);
    const x0 = e.x + e.l / 2, y0 = e.y + 2, xc = cible.x + 26, yc = cible.y - tc.h + 12;
    // étape agent : workflows demande la session à harness, et c’est harness qui fait travailler Pi
    const viaHarness = !pil.local && encours.g.pilote.etape === "agent" && pil.par === "workflows" && M.harness;
    const x1 = viaHarness ? M.harness[0] - 8 : xc, y1 = viaHarness ? M.harness[1] + 60 : yc;
    ctx.save();
    ctx.globalAlpha = dt < 0.8 ? 1 : lisse((1.1 - dt) / 0.3);
    ctx.strokeStyle = couleur; ctx.lineWidth = 5; ctx.setLineDash([16, 12]); ctx.lineDashOffset = -horloge * 80;
    ctx.beginPath(); ctx.moveTo(x0, y0); ctx.quadraticCurveTo((x0 + x1) / 2, Math.min(y0, y1) - 90, x1, y1); ctx.stroke();
    ctx.setLineDash([]);
    ctx.fillStyle = couleur; ctx.beginPath(); ctx.arc(x1, y1, 9, 0, Math.PI * 2); ctx.fill();
    if (viaHarness && dt > 0.25) {
      const dv = dt - 0.25, hx = M.harness[0] - 8, hy = M.harness[1] + 100;
      ctx.globalAlpha = dv < 0.9 ? lisse(dv / 0.15) : lisse((1.4 - dv) / 0.3);
      ctx.strokeStyle = "#9d8cff"; ctx.setLineDash([16, 12]);
      ctx.beginPath(); ctx.moveTo(hx, hy); ctx.quadraticCurveTo((hx + xc) / 2, Math.min(hy, yc) - 120, xc, yc); ctx.stroke();
      ctx.setLineDash([]);
      ctx.fillStyle = "#9d8cff"; ctx.beginPath(); ctx.arc(xc, yc, 9, 0, Math.PI * 2); ctx.fill();
      ctx.font = `bold 19px ${POLICE}`;
      const mot = encours.g.pilote.local ? "Pi local" : "session harness", l = ctx.measureText(mot).width, sx = hx - l / 2 - 30, sy = hy + 44;
      ctx.fillStyle = "#5b4fc7"; rrect(sx - l / 2 - 12, sy - 15, l + 24, 30, 15); ctx.fill();
      ctx.fillStyle = "#ffffff"; ctx.textAlign = "center"; ctx.textBaseline = "middle"; ctx.fillText(mot, sx, sy + 1);
      ctx.globalAlpha = dt < 0.8 ? 1 : lisse((1.1 - dt) / 0.3);
    }
    if (encours.g.pilote.etape) {
      const mot2 = encours.g.pilote.etape;
      ctx.font = `bold 19px ${POLICE}`;
      const l2 = ctx.measureText(mot2).width, px0 = x0 - 20, py0 = y0 - 40;
      ctx.fillStyle = PILOTE[pil.par][0]; rrect(px0 - l2 / 2 - 12, py0 - 15, l2 + 24, 30, 15); ctx.fill();
      ctx.fillStyle = "#ffffff"; ctx.textAlign = "center"; ctx.textBaseline = "middle"; ctx.fillText(mot2, px0, py0 + 1);
    }
    ctx.restore();
  }

  /** Bandeau au sol : qui pilote l’étape en cours (page web, run workflows, terminal) et qui agit (code, Pi, humain). */
  function dessinerConsole() {
    const e = etat.dernier;
    if (!e || !etat.pilote || !etat.postits.size) return;
    const pil = etat.pilote, [cp, motP] = PILOTE[pil.par] || PILOTE.inconnu, [ca, motA] = AGIT[agit(e)];
    const x0 = 150, x1 = 1770, y0 = 958, h = 92;
    ctx.save();
    ctx.fillStyle = "rgba(24,29,35,.88)"; rrect(x0, y0, x1 - x0, h, 14); ctx.fill();
    ctx.font = `600 16px ${POLICE}`; ctx.fillStyle = "#9aa6b2"; ctx.textAlign = "left"; ctx.textBaseline = "middle";
    ctx.fillText(pil.par === "workflows" ? "QUI PILOTE CETTE ÉTAPE · le run workflows tourne dans le host harness" : "QUI PILOTE CETTE ÉTAPE", x0 + 20, y0 + 22);
    ctx.textAlign = "right"; ctx.fillText("QUI AGIT", x1 - 20, y0 + 22);
    const pastille = (x, y, couleur, mot, droite) => {
      ctx.font = `bold 21px ${POLICE}`;
      const l = ctx.measureText(mot).width + 26, gx = droite ? x - l : x;
      ctx.fillStyle = couleur; rrect(gx, y - 17, l, 34, 17); ctx.fill();
      ctx.fillStyle = "#ffffff"; ctx.textAlign = "center"; ctx.fillText(mot, gx + l / 2, y + 1);
      return l;
    };
    const ym = y0 + 60;
    const lp = pastille(x0 + 20, ym, cp, motP, false);
    const la = pastille(x1 - 20, ym, ca, motA, true);
    ctx.font = `21px ui-monospace, "Cascadia Mono", Consolas, monospace`;
    ctx.fillStyle = pil.par === "workflows" ? "#bff3ee" : "#dbe7f3"; ctx.textAlign = "left";
    let texte = pil.texte;
    const place = x1 - x0 - lp - la - 80;
    while (texte.length > 4 && ctx.measureText(texte).width > place) texte = texte.slice(0, -2);
    if (texte !== pil.texte) texte = texte.slice(0, -1) + "…";
    ctx.fillText(texte, x0 + 20 + lp + 18, ym + 1);
    ctx.restore();
  }

  function dessinerPlaque(nom) {
    const t = taille(nom), [x, y] = t.plaque, actif = etat.actif === nom;
    // quand un run workflows (ou le terminal) enchaîne les étapes, c’est lui qui tient le rôle d’orchestratrice
    const role = nom === "orch" && etat.pilote && (etat.pilote.par === "workflows" || etat.pilote.par === "terminal");
    const texte = role ? `${t.nom} · ${etat.pilote.par === "workflows" ? "run workflows" : "terminal"}` : t.nom;
    ctx.font = `bold 22px ${POLICE}`;
    const l = ctx.measureText(texte).width;
    ctx.fillStyle = role ? (actif ? "#13a3a3" : PILOTE[etat.pilote.par][0]) : actif ? "rgba(15,138,138,.96)"
      : etat.selection === nom ? "rgba(29,66,99,.96)" : "rgba(19,48,74,.9)";
    rrect(x - l / 2 - 11, y - 15, l + 22, 30, 9); ctx.fill();
    ctx.fillStyle = "#ffffff"; ctx.textAlign = "center"; ctx.textBaseline = "middle";
    ctx.fillText(texte, x, y + 1);
  }

  function dessinerBulle(nom, b) {
    const p = etat.persos[nom], t = taille(nom);
    const entree = lisse((horloge - b.t0) / 0.15), sortie = b.fin === Infinity ? 1 : lisse(1 - (horloge - b.fin) / 0.3);
    const a = Math.min(entree, sortie);
    if (a <= 0) return;
    const [fond, encre] = STYLES[b.style] || STYLES.neutre;
    ctx.save(); ctx.globalAlpha = a;
    const [couleurTag, motTag] = AGIT[b.agit] || AGIT.code;
    ctx.font = `bold 17px ${POLICE}`;
    const lt = ctx.measureText(motTag).width + 16;
    ctx.font = `bold 25px ${POLICE}`;
    const l = lt + 10 + ctx.measureText(b.texte).width, ay = p.y - t.h + 30;
    // à droite de la tête, ou à gauche si la bulle sortirait du bureau
    const gauche = p.x + 46 + l + 28 > 1900;
    const pointe = gauche ? p.x - 22 : p.x + 32, bord = gauche ? p.x - 46 : p.x + 46;
    const x0 = gauche ? bord - l - 28 : bord, x1 = x0 + l + 28, y0 = ay - 25;
    ctx.fillStyle = fond; ctx.strokeStyle = "#2a2e34"; ctx.lineWidth = 3;
    rrect(x0, y0, x1 - x0, 50, 13); ctx.fill(); ctx.stroke();
    const cote = gauche ? x1 - 1 : x0 + 1;
    ctx.beginPath(); ctx.moveTo(cote, ay - 8); ctx.lineTo(pointe, ay + 2); ctx.lineTo(cote, ay + 8); ctx.closePath(); ctx.fill();
    ctx.beginPath(); ctx.moveTo(cote - (gauche ? -1 : 1), ay - 8); ctx.lineTo(pointe, ay + 2); ctx.lineTo(cote - (gauche ? -1 : 1), ay + 8); ctx.stroke();
    // étiquette : code, Pi ou humain (inversée si la bulle a déjà cette couleur)
    const inverse = couleurTag === fond;
    ctx.fillStyle = inverse ? "#ffffff" : couleurTag; rrect(x0 + 14, ay - 13, lt, 26, 13); ctx.fill();
    ctx.font = `bold 17px ${POLICE}`; ctx.fillStyle = inverse ? couleurTag : "#ffffff"; ctx.textAlign = "center"; ctx.textBaseline = "middle";
    ctx.fillText(motTag, x0 + 14 + lt / 2, ay + 1);
    ctx.font = `bold 25px ${POLICE}`; ctx.fillStyle = encre; ctx.textAlign = "left";
    ctx.fillText(b.texte, x0 + 14 + lt + 10, ay + 1);
    ctx.restore();
  }

  function dessinerJeton(x, y, texte) {
    ctx.fillStyle = "#0b6467"; rrect(x - 30, y - 20, 28, 12, 4); ctx.fill();
    ctx.fillStyle = "#0e7c80"; ctx.strokeStyle = "#08484a"; ctx.lineWidth = 2;
    rrect(x - 30, y - 14, 60, 36, 5); ctx.fill(); ctx.stroke();
    ctx.font = `bold ${texte.length > 5 ? 15 : 19}px ${POLICE}`; ctx.fillStyle = "#ffffff"; ctx.textAlign = "center"; ctx.textBaseline = "middle";
    ctx.fillText(texte, x, y + 5);
  }

  function dessinerTableau() {
    if (!etat.postits.size) return;
    const [x0, y0, x1, y1] = M.tableau;
    ctx.fillStyle = "#eef1f3"; ctx.fillRect(x0, y0, x1 - x0, y1 - y0);
    for (const p of postits()) {
      const info = etat.postits.get(p.dossier), [fond, encre, signe] = POSTIT[info.statut] || POSTIT.a_traiter;
      const pop = lisse((horloge - info.pop) / 0.25), echelle = 0.6 + 0.4 * doux(pop);
      const enMain = etat.jetons[p.dossier] && etat.jetons[p.dossier].vers !== "tableau";
      ctx.save();
      ctx.translate(p.x + p.l / 2, p.y + p.h / 2); ctx.scale(echelle, echelle);
      ctx.globalAlpha = enMain ? 0.35 : 1;
      ctx.fillStyle = "rgba(0,0,0,.18)"; ctx.fillRect(-p.l / 2 + 3, -p.h / 2 + 4, p.l, p.h);
      ctx.fillStyle = fond; ctx.fillRect(-p.l / 2, -p.h / 2, p.l, p.h);
      ctx.fillStyle = "rgba(0,0,0,.12)"; ctx.fillRect(-p.l / 2, p.h / 2 - 5, p.l, 5);
      ctx.fillStyle = encre; ctx.textAlign = "center"; ctx.textBaseline = "middle";
      ctx.font = `bold ${p.dossier.length > 8 ? 14 : 19}px ${POLICE}`; ctx.fillText(court(p.dossier), 0, -13);
      ctx.font = `bold 24px ${POLICE}`; ctx.fillText(signe, 0, 14);
      if (info.revue) {
        ctx.fillStyle = info.revue === "piece" ? "#8a5a00" : "#13304a";
        ctx.beginPath(); ctx.arc(p.l / 2 - 4, -p.h / 2 + 4, 12, 0, Math.PI * 2); ctx.fill();
        ctx.fillStyle = "#ffffff"; ctx.font = `bold 13px ${POLICE}`; ctx.fillText(info.revue === "piece" ? "✉" : "✓", p.l / 2 - 4, -p.h / 2 + 5);
      }
      ctx.restore();
    }
  }

  function dessinerAttente() {
    let n = 0;
    for (const p of etat.postits.values()) if (!p.revue && (p.statut === "sans_ecart" || p.statut === "a_examiner")) n++;
    if (!n || etat.persos.humain.chemin) return;
    const p = etat.persos.humain, t = taille("humain"), x = p.x, y = p.y - t.h - 12;
    const texte = `${n} à décider`;
    ctx.font = `bold 18px ${POLICE}`;
    const l = ctx.measureText(texte).width;
    ctx.fillStyle = "#13304a"; rrect(x - l / 2 - 12, y - 14, l + 24, 28, 14); ctx.fill();
    ctx.fillStyle = "#ffffff"; ctx.textAlign = "center"; ctx.textBaseline = "middle"; ctx.fillText(texte, x, y + 1);
  }

  function dessinerBilan() {
    const p = etat.persos.orch, t = taille("orch"), b = etat.bilan, dt = horloge - b.t0;
    const morceaux = b.texte.split(" · ");
    const lignes = [morceaux.slice(0, 2).join(" · "), morceaux.slice(2).join(" · ")].filter(Boolean);
    ctx.save(); ctx.globalAlpha = lisse(dt / 0.2) * lisse((b.fin - horloge) / 0.3);
    ctx.font = `bold 26px ${POLICE}`;
    const l = Math.max(...lignes.map((t) => ctx.measureText(t).width)), h = 14 + lignes.length * 32;
    const x = Math.min(Math.max(p.x, l / 2 + 30), 1890 - l / 2), y = p.y - t.h - 8;
    ctx.fillStyle = "#ffffff"; ctx.strokeStyle = "#2a2e34"; ctx.lineWidth = 3;
    rrect(x - l / 2 - 16, y - 6 - h, l + 32, h, 12); ctx.fill(); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(p.x - 9, y - 8); ctx.lineTo(p.x, y + 4); ctx.lineTo(p.x + 9, y - 8); ctx.closePath(); ctx.fill();
    ctx.beginPath(); ctx.moveTo(p.x - 9, y - 6); ctx.lineTo(p.x, y + 4); ctx.lineTo(p.x + 9, y - 6); ctx.stroke();
    ctx.fillStyle = "#13304a"; ctx.textAlign = "center"; ctx.textBaseline = "middle"; lignes.forEach((t, i) => ctx.fillText(t, x, y - 6 - h + 23 + i * 32));
    ETAPES.slice(1).forEach((nom, i) => {
      if (dt < 0.8 + i * 0.15) return;
      const q = etat.persos[nom], tq = taille(nom), cx = q.x + 40, cy = q.y - tq.h + 24;
      ctx.fillStyle = "#0e7c80"; ctx.strokeStyle = "#ffffff"; ctx.lineWidth = 3;
      ctx.beginPath(); ctx.arc(cx, cy, 17, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
      ctx.fillStyle = "#ffffff"; ctx.font = `bold 21px ${POLICE}`; ctx.fillText("✓", cx, cy + 1);
    });
    ctx.restore();
  }

  function dessinerAttenteLot() {
    ctx.save();
    ctx.fillStyle = "rgba(19,48,74,.9)"; rrect(460, 900, 1000, 120, 20); ctx.fill();
    ctx.fillStyle = "#ffffff"; ctx.textAlign = "center"; ctx.textBaseline = "middle";
    ctx.font = `bold 34px ${POLICE}`; ctx.fillText("Le bureau attend un lot", 960, 942);
    ctx.fillStyle = "#c9d6e0"; ctx.font = `24px ${POLICE}`;
    ctx.fillText("« Charger le jeu » puis « Lancer les contrôles » : chaque étape du journal s’animera ici", 960, 986);
    ctx.restore();
  }

  /* ── HTML autour du dessin ── */
  function construire(conteneur) {
    racine = conteneur;
    racine.innerHTML = `
      <div class="bureau-barre">
        <button type="button" class="principal" data-bureau="rejouer">Rejouer le dernier lot</button>
        <button type="button" data-bureau="pause">Pause animation</button>
        <div class="segment" role="group" aria-label="Vitesse">
          ${[1, 2, 4].map((v) => `<button type="button" data-vitesse="${v}" class="${v === 1 ? "actif" : ""}">×${v}</button>`).join("")}
        </div>
        <button type="button" data-bureau="reunion">Réunir l’équipe</button>
        <span class="espace"></span>
        <span class="bureau-etat" id="bureau-etat" aria-live="polite"></span>
      </div>
      <div class="bureau-corps">
        <div class="bureau-scene"><canvas id="bureau-toile" width="1920" height="1080" role="img"
          aria-label="Le bureau de la cellule : l’orchestratrice, les 7 fonctions, le juge et le contrôleur humain. Le dossier passe de main en main à chaque étape du journal."></canvas></div>
        <aside class="bureau-cote">
          <ol class="bureau-etapes" id="bureau-etapes" aria-label="Étapes du dossier en cours"></ol>
          <div class="bureau-legende" id="bureau-legende" aria-live="polite"></div>
          <div class="bureau-lire">
            <h4>Comment lire</h4>
            <dl>
              <dt>F002</dt><dd>la facture n°2 du jeu fictif (6 factures F001 à F006)</dd>
              <dt>DOS-F002</dt><dd>le dossier de contrôle ouvert pour la facture F002</dd>
              <dt>v1, v2</dt><dd>la version de l’analyse du dossier · v2 quand il est repris avec de nouvelles pièces</dd>
              <dt>PO-002</dt><dd>le bon de commande</dd>
              <dt>REC-002</dt><dd>la réception de la marchandise</dd>
              <dt>S02</dt><dd>le fournisseur</dd>
            </dl>
            <h4>Qui agit</h4>
            <p><span class="pil agit-code">code</span> une règle de l’app, sans IA<br>
              <span class="pil agit-pi">Pi</span> l’agent IA · halo violet, il rédige la note et le juge la note sur 5<br>
              <span class="pil agit-humain">humain</span> le contrôleur décide</p>
            <h4>Qui pilote</h4>
            <p><span class="pil pil-workflows">workflows</span> le script du run enchaîne les étapes · écran <code>&gt;_</code> allumé et trait turquoise vers la fonction · <b>sh</b> commande, <b>agent</b> Pi, <b>input</b> question à l’humain<br>
              <span class="pil pil-harness">harness</span> le host du workflow · en pilotage local, le bureau lance Pi via un relais privé. Le trait violet rejoue une intervention enregistrée.<br>
              <span class="pil pil-app">page web</span> un bouton de l’app</p>
            <h4>Tableau blanc</h4>
            <p class="bureau-cle">un post-it par dossier<br>
              <span class="cle sans">✓</span> sans écart <span class="cle examiner">!</span> à examiner <span class="cle completer">+</span> à compléter<br>
              <span class="cle revue">✓</span> revue faite <span class="cle piece">✉</span> pièce demandée</p>
          </div>
        </aside>
      </div>
      <h3 class="bureau-titre">L’équipe</h3>
      <div class="bureau-fiches" id="bureau-fiches"></div>`;
    toile = racine.querySelector("#bureau-toile");
    ctx = toile.getContext("2d");
    toile.addEventListener("click", cliquerToile);
    racine.addEventListener("click", cliquerBouton);
  }

  function afficherBarre() {
    if (!racine) return;
    const enCours = mode === "relecture" ? `Relecture · ${relecture.fait} / ${relecture.total}` :
      file.length ? `En direct · ${file.length} étape${file.length > 1 ? "s" : ""} à jouer` : "En direct · à jour";
    racine.querySelector("#bureau-etat").textContent = pause ? `En pause · ${enCours.toLowerCase()}` : enCours;
    racine.querySelector('[data-bureau="pause"]').textContent = pause ? "Reprendre l’animation" : "Pause animation";
    racine.querySelector('[data-bureau="rejouer"]').disabled = !historique.length;
    racine.querySelector('[data-bureau="reunion"]').textContent = etat.reunion ? "Terminer la réunion" : "Réunir l’équipe";
    racine.querySelectorAll("[data-vitesse]").forEach((b) => b.classList.toggle("actif", Number(b.dataset.vitesse) === vitesse));
  }

  function afficherLegende(e, g) {
    if (!racine) return;
    const zone = racine.querySelector("#bureau-legende");
    if (!e) {
      zone.innerHTML = etat.postits.size ? `<p class="doux">Le bureau montre l’état actuel des dossiers. « Rejouer le dernier lot » refait le parcours étape par étape.</p>`
        : `<p class="doux">Aucun événement pour l’instant.</p>`;
      return;
    }
    const nom = g.qui === "juge" ? "05 Analyse des écarts · juge" : g.qui === "humain" ? `06 Circuit de validation · ${esc((e.actor || "").replace("humain:", "humain "))}`
      : g.qui === "orch" ? "Orchestrateur de processus" : `${NUM[g.qui]} ${e.fonction || ""}${e.actor === "pi" ? " · Pi" : ""}`;
    const pil = g.pilote, a = g.agit;
    const dossier = e.case_id ? `<p class="bureau-dos"><b>${esc(e.case_id)}</b> = ${esc(lireDossier(e.case_id) || "dossier")}${
      e.analysis_version ? ` · <b>v${e.analysis_version}</b> = analyse n°${e.analysis_version}` : ""}</p>` : "";
    zone.innerHTML = `<p><strong>${e.case_id ? esc(e.case_id) + (e.analysis_version ? " v" + e.analysis_version : "") + " · " : ""}${esc(nom)}</strong>
      <span class="puce ${PUCE_STATUT[e.status] || "p-neutre"}">${esc(LIB_STATUT[e.status] || e.status)}</span></p>
      ${dossier}
      <p class="bureau-qui"><span class="pil pil-${pil.par}">${esc((PILOTE[pil.par] || PILOTE.inconnu)[1])}</span> ${esc(pil.texte)}</p>
      <p class="bureau-qui"><span class="pil agit-${a}">${esc(AGIT[a][1])}</span> ${esc(QUI_AGIT[a])}</p>
      <p><span class="bureau-action">${esc(e.action)}</span> · ${esc(e.detail || "")}</p>`;
  }

  function afficherEtapes() {
    if (!racine) return;
    const s = etat.courant && etat.etapes[etat.courant];
    const libelles = { orch: "Orchestratrice", f01: "01 Lecture", f02: "02 Référentiel", f03: "03 Rapprochement", f04: "04 Cohérence",
                       f05: "05 Analyse", f06: "06 Validation", f07: "07 Traçabilité" };
    const etapeActive = etat.actif === "juge" ? "f05" : etat.actif === "humain" ? "f06" : etat.actif;
    const classe = { OK: "fait", ATTENTION: "alerte", BLOQUE: "erreur", ERREUR: "erreur", EN_ATTENTE: "attente", EN_COURS: "cours", NON_EXECUTEE: "saute" };
    const titre = s ? `<li class="dossier">${esc(etat.courant)}${s.version ? " v" + s.version : ""}</li>` : `<li class="dossier">Aucun dossier</li>`;
    racine.querySelector("#bureau-etapes").innerHTML = titre + ETAPES.map((n) => {
      const st = s && s.statuts[n];
      const note = s && s.notes[n] ? `<small>${esc(s.notes[n])}</small>` : "";
      const qui = s && s.agit[n] && s.agit[n] !== "code" ? ` <span class="pil agit-${s.agit[n]}">${esc(AGIT[s.agit[n]][1])}</span>` : "";
      return `<li class="${st ? classe[st] || "" : ""}${etapeActive === n && encours ? " actif" : ""}" data-perso="${n}"><span>${esc(libelles[n])}${qui}</span>${note}</li>`;
    }).join("");
  }

  function afficherFiches() {
    if (!racine) return;
    racine.querySelector("#bureau-fiches").innerHTML = ORDRE.map((n) => {
      const t = taille(n), [exec, mission] = FICHES[n], m = etat.missions[n];
      const d = etat.derniers[n];
      const dernier = d ? `${d.case_id ? esc(d.case_id) + " · " : ""}${esc(bulle(d).texte)}` : "rien pour l’instant";
      return `<button type="button" class="fiche${etat.selection === n ? " choisie" : ""}${etat.actif === n ? " active" : ""}" data-perso="${n}">
        <img src="/bureau/${t.image}" alt="" width="${Math.round(t.l / 2)}" height="${Math.round(t.h / 2)}">
        <span class="fiche-texte"><strong>${esc(t.nom)}</strong><span class="tag exec">${esc(m ? m.execution : exec)}</span>
        <span class="fiche-mission">${esc(m ? m.mission : mission)}${n === "orch" ? " · En run workflows, c’est le script controle-factures.js qui tient ce rôle" : ""}</span>
        <span class="fiche-dernier">Dernier geste · ${dernier}</span></span></button>`;
    }).join("");
  }

  function choisir(nom) {
    etat.selection = etat.selection === nom ? null : nom;
    afficherFiches();
  }

  function cliquerToile(ev) {
    const r = toile.getBoundingClientRect();
    const x = (ev.clientX - r.left) * toile.width / r.width, y = (ev.clientY - r.top) * toile.height / r.height;
    const touche = ORDRE.filter((n) => {
      const p = etat.persos[n], t = taille(n);
      return !p.cache && x >= p.x - t.l / 2 && x <= p.x + t.l / 2 && y >= p.y - t.h && y <= p.y;
    }).sort((a, b) => etat.persos[b].y - etat.persos[a].y)[0];
    if (touche) choisir(touche);
  }

  function cliquerBouton(ev) {
    const b = ev.target.closest("button");
    if (!b || !racine.contains(b)) return;
    if (b.dataset.vitesse) { vitesse = Number(b.dataset.vitesse); afficherBarre(); return; }
    if (b.dataset.perso && b.classList.contains("fiche")) { choisir(b.dataset.perso); return; }
    const quoi = b.dataset.bureau;
    if (quoi === "pause") { pause = !pause; afficherBarre(); }
    if (quoi === "rejouer") rejouer();
    if (quoi === "reunion") reunion();
  }

  function reunion() {
    etat.reunion = !etat.reunion;
    const autres = ORDRE.filter((n) => n !== "orch");
    ORDRE.forEach((nom, i) => {
      const p = etat.persos[nom];
      const aller = cheminReunion(nom, Math.max(0, autres.indexOf(nom)));
      const depart = { x: p.x, y: p.y };
      marcher(nom, etat.reunion ? [depart, ...aller.slice(1)] : [depart, ...aller.slice(0, -1).reverse()], i * 0.12);
    });
    afficherBarre();
  }

  /* ── Journal ── */
  let historique = [];

  async function sonder() {
    clearTimeout(sondage);
    if (!visible || sondageEnCours || !racine) return;
    sondageEnCours = true;
    try {
      const r = await fetch(`/api/bureau?depuis=${dernierPk}`);
      const data = await r.json();
      if (!r.ok || data.ok === false) throw new Error(data.message || `Erreur ${r.status}`);
      const nouveaux = data.evenements || [];
      if (nouveaux.length) {
        dernierPk = nouveaux[nouveaux.length - 1].event_pk;
        historique.push(...nouveaux);
        if (!connu || (cache && nouveaux.length > 30)) {
          // premier chargement, ou retour sur l’onglet après un long run : on se met à jour sans rejouer
          for (const e of [...file, ...nouveaux]) appliquer(e, geste(e));
          file = []; mode = "direct";
          for (const dossier of Object.keys(etat.jetons)) envoyer(dossier, "tableau");
          afficherLegende(null); afficherEtapes(); afficherFiches();
        } else {
          file.push(...nouveaux);
          if (mode === "relecture") relecture.total += nouveaux.length;
        }
      } else if (!connu) {
        afficherLegende(null); afficherEtapes(); afficherFiches();
      }
      connu = true; cache = false;
      afficherBarre();
    } catch (e) {
      if (racine) racine.querySelector("#bureau-etat").textContent = "Journal injoignable · nouvel essai dans un instant";
    } finally {
      sondageEnCours = false;
      if (visible) sondage = setTimeout(sonder, 1500);
    }
  }

  function rejouer() {
    if (!historique.length) return;
    const i = debutDernierLot(historique);
    // état d’avant le lot, sans animation
    etat.postits.clear(); etat.etapes = {}; etat.derniers = {}; etat.jetons = {}; etat.bulles = {}; etat.courant = null;
    etat.pi = false; etat.bilan = null; etat.actif = null; encours = null; etat.pilote = null; etat.dernier = null;
    for (const e of historique.slice(0, i)) appliquer(e, geste(e));
    for (const nom of ORDRE) if (!etat.reunion) { const p = place(nom); Object.assign(etat.persos[nom], { x: p.x, y: p.y, chemin: null, cache: false }); }
    file = historique.slice(i);
    mode = "relecture"; relecture = { total: file.length, fait: 0 }; pause = false;
    afficherLegende(null); afficherEtapes(); afficherFiches(); afficherBarre();
  }

  /* ── Entrée publique ── */
  async function montrer(conteneur, etatApp) {
    if (etatApp && etatApp.fonctions) {
      for (const f of etatApp.fonctions) {
        const nom = f.id === "orchestrateur" ? "orch" : PERSO[f.id];
        if (nom) etat.missions[nom] = { mission: f.mission, execution: f.execution };
      }
    }
    if (visible) { if (racine) { afficherFiches(); sonder(); } return; }
    visible = true;
    try { await chargerImages(); } catch (e) {
      conteneur.innerHTML = `<p class="vide">${esc(e.message)}</p>`;
      visible = false; return;
    }
    if (!racine) {
      construire(conteneur);
      initPersos(!reduit);
      if (reduit) entreeFaite = true;
    }
    afficherBarre(); afficherFiches(); afficherEtapes();
    avant = 0;
    if (!raf) raf = requestAnimationFrame(tic);
    sonder();
  }

  function cacher() {
    if (!visible) return;
    visible = false; cache = true;
    clearTimeout(sondage);
    if (raf) cancelAnimationFrame(raf);
    raf = 0;
  }

  global.Bureau = { montrer, cacher, ...LOGIQUE, _etat: etat };
})(typeof window !== "undefined" ? window : globalThis);
