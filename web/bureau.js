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

  /** Le geste à jouer pour un événement : qui, quelle bulle, quel dossier passe de main, combien de temps (à vitesse x1). */
  function geste(e) {
    const g = { qui: qui(e), bulle: bulle(e), dossier: e.case_id || null, duree: 1.15, tableau: suiviTableau(e) };
    if (e.action === "Dossier créé") { g.duree = 0.4; g.dossier = null; }
    if (e.action === "Compteurs mis à jour") { g.duree = 5.5; g.bilan = lireBilan(e.detail); }
    if (e.action === "Appel Pi lancé") { g.pi = "debut"; g.duree = 1.5; }
    if (e.action === "Réponse Pi" || e.action === "Appel Pi interrompu") g.pi = "fin";
    if (e.action === "Base de démonstration remise à zéro") g.efface = true;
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

  const LOGIQUE = { qui, bulle, suiviTableau, lireBilan, geste, debutDernierLot, court, ORDRE, ETAPES };
  if (typeof module === "object" && module.exports) { module.exports = LOGIQUE; return; }

  /* ── 2. Le dessin ── */
  const K = 3, VITESSE_MARCHE = 380, VOL = 0.5;      // pixels par seconde, durée d’un passage de dossier
  const POLICE = '"Segoe UI", system-ui, -apple-system, "Helvetica Neue", Arial, sans-serif';
  const STYLES = { neutre: ["#ffffff", "#13304a"], ok: ["#e6f5f4", "#0b5e61"], alerte: ["#fdf1dc", "#8a5a00"],
                   erreur: ["#fdeceb", "#a11d1d"], humain: ["#13304a", "#ffffff"], pi: ["#eeeefb", "#3e3e93"] };
  const POSTIT = { a_traiter: ["#d5dadf", "#55606b", "…"], sans_ecart: ["#2bb3b1", "#ffffff", "✓"], a_examiner: ["#e9c46a", "#5c3d00", "!"],
                   a_completer: ["#6c9bd2", "#ffffff", "+"], bloque: ["#e07a5f", "#ffffff", "×"] };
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
        s = etat.etapes[e.case_id] = { version: e.analysis_version || (s && s.version) || null, statuts: {}, notes: {} };
      }
      if (e.action === "Contexte transmis") s.statuts = { orch: "EN_COURS" };
      const etape = g.qui === "juge" ? "f05" : g.qui === "humain" ? "f06" : g.qui;
      if (e.action !== "Dossier créé") s.statuts[etape] = e.status;
      if (g.qui === "juge" || e.actor === "pi") s.notes.f05 = g.bulle.texte.replace(" note retenue", "");
      if (g.qui === "humain") s.notes.f06 = g.bulle.texte;
      if (e.action === "Analyse enregistrée" && s.statuts.orch === "EN_COURS") s.statuts.orch = "OK";
      etat.courant = e.case_id;
    }
    if (g.pi === "debut") etat.pi = true;
    if (g.pi === "fin") etat.pi = false;
    etat.derniers[g.qui] = e;
  }

  function jouer(e) {
    const g = geste(e);
    const fin = horloge + g.duree;
    encours = { e, g, fin };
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
    if (etat.pi) dessinerPi();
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
    if (etat.selection === nom) {
      ctx.fillStyle = "rgba(15,138,138,.35)";
      ctx.beginPath(); ctx.ellipse(p.x, p.y - 4, t.l * 0.62, 12, 0, 0, Math.PI * 2); ctx.fill();
    }
    ctx.drawImage(IMG[t.image], x, y);
  }

  function dessinerPlaque(nom) {
    const t = taille(nom), [x, y] = t.plaque, actif = etat.actif === nom;
    ctx.font = `bold 22px ${POLICE}`;
    const l = ctx.measureText(t.nom).width;
    ctx.fillStyle = actif ? "rgba(15,138,138,.96)" : etat.selection === nom ? "rgba(29,66,99,.96)" : "rgba(19,48,74,.9)";
    rrect(x - l / 2 - 11, y - 15, l + 22, 30, 9); ctx.fill();
    ctx.fillStyle = "#ffffff"; ctx.textAlign = "center"; ctx.textBaseline = "middle";
    ctx.fillText(t.nom, x, y + 1);
  }

  function dessinerBulle(nom, b) {
    const p = etat.persos[nom], t = taille(nom);
    const entree = lisse((horloge - b.t0) / 0.15), sortie = b.fin === Infinity ? 1 : lisse(1 - (horloge - b.fin) / 0.3);
    const a = Math.min(entree, sortie);
    if (a <= 0) return;
    const [fond, encre] = STYLES[b.style] || STYLES.neutre;
    ctx.save(); ctx.globalAlpha = a;
    ctx.font = `bold 25px ${POLICE}`;
    const l = ctx.measureText(b.texte).width, ay = p.y - t.h + 30;
    // à droite de la tête, ou à gauche si la bulle sortirait du bureau
    const gauche = p.x + 46 + l + 28 > 1900;
    const pointe = gauche ? p.x - 22 : p.x + 32, bord = gauche ? p.x - 46 : p.x + 46;
    const x0 = gauche ? bord - l - 28 : bord, x1 = x0 + l + 28, y0 = ay - 25;
    ctx.fillStyle = fond; ctx.strokeStyle = "#2a2e34"; ctx.lineWidth = 3;
    rrect(x0, y0, x1 - x0, 50, 13); ctx.fill(); ctx.stroke();
    const cote = gauche ? x1 - 1 : x0 + 1;
    ctx.beginPath(); ctx.moveTo(cote, ay - 8); ctx.lineTo(pointe, ay + 2); ctx.lineTo(cote, ay + 8); ctx.closePath(); ctx.fill();
    ctx.beginPath(); ctx.moveTo(cote - (gauche ? -1 : 1), ay - 8); ctx.lineTo(pointe, ay + 2); ctx.lineTo(cote - (gauche ? -1 : 1), ay + 8); ctx.stroke();
    ctx.fillStyle = encre; ctx.textAlign = "center"; ctx.textBaseline = "middle";
    ctx.fillText(b.texte, (x0 + x1) / 2, ay + 1);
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

  function dessinerPi() {
    const p = etat.persos.f05, t = taille("f05"), x = p.x - 112, y = p.y - t.h + 22;
    const points = ".".repeat(1 + (Math.floor(horloge * 3) % 3));
    ctx.font = `bold 20px ${POLICE}`;
    const texte = `Pi travaille${points}`;
    ctx.fillStyle = "#3e3e93"; rrect(x - 86, y - 17, 172, 34, 17); ctx.fill();
    ctx.fillStyle = "#ffffff"; ctx.textAlign = "left"; ctx.textBaseline = "middle"; ctx.fillText(texte, x - 70, y + 1);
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
        <button type="button" data-bureau="pause">Pause</button>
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
          <p class="bureau-cle">Tableau blanc · un post-it par dossier<br>
            <span class="cle sans">✓</span> sans écart <span class="cle examiner">!</span> à examiner <span class="cle completer">+</span> à compléter<br>
            <span class="cle revue">✓</span> revue faite <span class="cle piece">✉</span> pièce demandée</p>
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
    racine.querySelector('[data-bureau="pause"]').textContent = pause ? "Reprendre" : "Pause";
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
    zone.innerHTML = `<p><strong>${e.case_id ? esc(e.case_id) + (e.analysis_version ? " v" + e.analysis_version : "") + " · " : ""}${esc(nom)}</strong>
      <span class="puce ${PUCE_STATUT[e.status] || "p-neutre"}">${esc(LIB_STATUT[e.status] || e.status)}</span></p>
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
      return `<li class="${st ? classe[st] || "" : ""}${etapeActive === n && encours ? " actif" : ""}" data-perso="${n}">${esc(libelles[n])}${note}</li>`;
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
        <span class="fiche-mission">${esc(m ? m.mission : mission)}</span>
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
    etat.pi = false; etat.bilan = null; etat.actif = null; encours = null;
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
