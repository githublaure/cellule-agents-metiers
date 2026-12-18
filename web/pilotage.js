"use strict";
const Pilotage = (() => {
  let timer, revision = 0, dernier, zone;
  const sel = name => zone.querySelector('[data-pilote="' + name + '"]');
  const duree = s => Math.floor(s/60) + " min " + String(s%60).padStart(2,"0") + " s";
  function afficher(p) {
    const fini = dernier?.actif && !p.actif;
    dernier = p;
    zone.hidden = false;
    zone.dataset.actif = p.actif;
    zone.querySelector("strong").textContent = p.etat;
    zone.querySelector("output").textContent = p.etape + (p.agent_s == null ? "" : " · " + p.agent_s + " / 120 s");
    const messages = [
      "Lot · " + duree(p.secondes) + " / 10 min",
      p.appels + " / 12 appels",
      "API distante · 0 €",
      p.serveur ? "Ollama dédié · actif" : "Ollama dédié · éteint",
      p.memoire ? "Modèle · " + (p.memoire/1e9).toFixed(1).replace(".", ",") + " Go au dernier relevé" : "Mémoire · —"
    ];
    zone.querySelectorAll(".mesures span").forEach((el,i) => el.textContent = messages[i]);
    sel("demarrer").disabled = p.actif || p.serveur;
    const pause = sel("pause") || sel("reprendre");
    pause.disabled = !p.actif;
    pause.dataset.pilote = p.pause ? "reprendre" : "pause";
    pause.textContent = p.pause ? "Reprendre le traitement" : "Suspendre le traitement";
    sel("urgence").disabled = !p.actif;
    sel("eteindre").disabled = !p.serveur && !p.actif;
    zone.querySelector("pre").textContent = p.journal.map(j => j.heure.slice(-8) + "  " + j.action).join("\n") || "Aucun appel.";
    if (fini) rafraichir();
  }
  async function lire(action) {
    const version = ++revision;
    clearTimeout(timer);
    try {
      const p = await api("/api/pilotage", action ? {action} : undefined);
      if (version === revision) afficher(p);
    } catch (e) {
      if (action) toast(e.message, true);
      else zone.querySelector("output").textContent = "Connexion perdue · vérifier le Terminal";
    } finally {
      if (version === revision && S.vue === "bureau") timer = setTimeout(lire, dernier?.actif ? 1000 : 3500);
    }
  }
  function montrer() {
    if (!zone) {
      zone = document.createElement("section");
      zone.className = "pilotage";
      zone.setAttribute("aria-label", "Pilotage du traitement local");
      zone.innerHTML = `
        <div class="ligne"><b>Pi · Qwen3 8B</b><strong>Connexion…</strong><output></output></div>
        <div class="ligne mesures"><span></span><span></span><span></span><span></span><span></span></div>
        <div class="ligne">
          <button data-pilote="demarrer" class="turquoise" disabled>Démarrer les agents</button>
          <button data-pilote="pause" disabled>Suspendre le traitement</button>
          <button data-pilote="urgence" disabled>Arrêt d’urgence</button>
          <button data-pilote="eteindre" disabled>Éteindre le serveur IA dédié</button>
        </div>
        <details><summary>Limites et dernières interventions</summary>
          <p>Pause après l’opération en cours. Les 10 min incluent les pauses. Deux essais par rôle et par dossier.
          Deux réponses identiques pour le même rôle et dossier interrompent le lot.
          L’arrêt coupe ce lot et son serveur. Les résultats déjà enregistrés restent disponibles.
          Extinction automatique 2 min après la fin. Les autres terminaux restent indépendants.</p>
          <pre></pre>
        </details>`;
      zone.addEventListener("click", e => {
        const a = e.target.dataset.pilote;
        if (!a) return;
        if (a === "eteindre" && !confirm("Arrêter ce lot et son serveur Ollama dédié ?")) return;
        if (a === "demarrer" && !confirm("Lancer les contrôles sur 6 dossiers fictifs avec Qwen3 local ? Les décisions resteront manuelles.")) return;
        lire(a);
      });
    }
    const conteneur = document.querySelector("#vue-bureau");
    if (zone.parentNode !== conteneur) conteneur.prepend(zone);
    lire();
  }
  return {montrer, cacher() { clearTimeout(timer); }};
})();
