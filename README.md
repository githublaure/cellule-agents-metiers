# Cellule d’agents métiers · démonstration Achats & Finance

Petite application locale qui contrôle six factures fournisseurs **fictives** (rapprochement facture, commande et réception), montre le travail de sept fonctions spécialisées coordonnées par un orchestrateur, et laisse un humain traiter les exceptions.

| | |
|---|---|
| Langage | Python 3.9 ou plus, **bibliothèque standard uniquement** (aucun `pip install`) |
| Base | SQLite locale : `var/cellule-demo.sqlite` |
| Interface | Page web locale servie par l’application : `http://127.0.0.1:8765` |
| IA | Aucune en mode démonstration. Pi en option, sur demande explicite |
| Données | Entièrement fictives. Aucune donnée ni procédure Oventi |

## Piloter un lot local depuis le bureau animé

Sur macOS ou Linux avec Python 3.9+, Node, Pi, workflows et Ollama déjà installés, vérifier que `ollama list` contient `qwen3:8b`. Depuis le dépôt, choisir un dossier neuf.

```bash
python3 cellule_cli.py copie-demo ../test-pilotage-01
cd ../test-pilotage-01
workflows check controle-factures
python3 app.py --pilotage --port 8769
```

Ouvrir http://127.0.0.1:8769 sur la même machine. Dans **Le bureau**, choisir **Démarrer les agents**. Le bouton charge les six dossiers fictifs et lance les contrôles. Après l’analyse, passer dans **Dossiers** pour les décisions humaines et les pièces de F005. Un avis favorable du juge ne vaut jamais autorisation de paiement. Vérifier les notes et les avis absents avant toute décision.

- **Suspendre le traitement** attend la fin de l’opération en cours. **Reprendre le traitement** poursuit le même lot. **Pause animation** ne touche qu’à la visualisation.
- **Arrêt d’urgence** interrompt le lot et éteint son serveur IA privé. Les écritures déjà validées restent consultables. Un arrêt est définitif pour cette exécution. Exporter le lot avant une éventuelle réinitialisation ou créer une nouvelle copie.
- **Éteindre le serveur IA dédié** coupe aussi le lot s’il est actif. Après une analyse complète, le serveur privé se ferme automatiquement au bout de deux minutes. Le modèle a une durée de maintien en mémoire de deux minutes après usage.
- Fermer l’onglet ne coupe pas le serveur web. Utiliser Ctrl+C dans le terminal qui affiche le port 8769. Les autres instances et les anciens essais lancés au terminal restent indépendants.

Le plafond est de 120 s par appel Pi et de 600 s pour la phase automatique, pauses incluses. Deux essais par rôle et par dossier, 12 requêtes au modèle maximum. Deux résultats JSON identiques pour un même rôle et dossier interrompent le lot. Un seul lot par instance. L’historique des actions est dans `var/pilotage.jsonl`, la sortie du processus dans `var/workflows.log`. La mémoire affichée correspond au dernier relevé du modèle sur le serveur privé.

Ce mode est limité à une copie locale sans tests ni évaluation. Le script workflows délègue ses étapes par un canal local temporaire au superviseur Python. Celui-ci utilise Pi en mode JSON avec une configuration temporaire, sans outils ni extensions, et impose le schéma de réponse via une passerelle à usage unique vers Ollama. Aucune clé distante, aucun téléchargement automatique de modèle. Ce dispositif limite les appels du bureau et ne constitue pas un pare-feu système. Les commandes manuelles avec `--ia` décrites plus bas utilisent les sessions harness habituelles et ne bénéficient pas de ces limites.

## 1. Lancer l’application

| Système | Commande, depuis le dossier `cellule-agents-metiers` |
|---|---|
| macOS / Linux / WSL | `python3 app.py` (dans WSL, ajouter `--no-browser` et ouvrir l’adresse dans le navigateur Windows) |
| Windows | `python app.py` avec Python du Microsoft Store (sans droits administrateur), ou `py app.py` avec l’installateur de python.org |

Le navigateur s’ouvre tout seul sur `http://127.0.0.1:8765`. Sinon, ouvrez cette adresse à la main. Arrêt : `Ctrl+C` dans le terminal.

| Option | Effet |
|---|---|
| `--port 9000` | Change le port |
| `--db chemin.sqlite` | Utilise une autre base de démonstration |
| `--no-browser` | N’ouvre pas le navigateur |

Le mode démonstration fonctionne **sans Pi, sans clé API et sans réseau**. La base est conservée entre deux lancements. Le bouton « Remise à zéro de la démo » efface uniquement cette base, après confirmation.

## 2. Conducteur de la démonstration (5 minutes)

| Temps | Cliquer | Ce que le public voit |
|---|---|---|
| 0:00 – 0:45 | **Charger le jeu**, puis **Lancer les contrôles** | L’orchestrateur et les 7 fonctions passent à l’état réel « Terminé ». 6 dossiers, **10 850,00 € HT**, 2 sans écart, 4 à examiner ou compléter |
| 0:45 – 1:30 | Onglet **Dossiers** | Le tableau : 2 dossiers sans écart et 4 à examiner ou compléter, avec la prochaine action de chacun |
| 1:30 – 2:30 | Ligne **DOS-F002**, puis **Expliquer cet écart** | 100 unités à 24 € facturées contre 22 € commandés : **écart de 200,00 € HT**. Les preuves F002, PO-002 et REC-002 sont consultables |
| 2:30 – 3:15 | Nom, « Demander une pièce ou une correction », **Enregistrer la demande**. Puis ligne **DOS-F004** | Une décision humaine horodatée et un brouillon (aucun message envoyé). F004 est un doublon **seulement potentiel**, sans affirmation de paiement |
| 3:15 – 4:15 | **Ajouter les pièces F005** → nom → **Confirmer l’association** → **Reprendre le dossier** | Même dossier, analyse **v2** sans écart, **v1 « À compléter » conservée** (bouton v1) |
| 4:15 – 5:00 | **Réimporter F001**, recharger la page (F5), **Exporter le lot** | Toujours 6 dossiers, aucune décision en double, historique conservé : **3 sans écart et 3 à examiner** |

Les cartes de la **Vue cellule** affichent le dernier événement réellement enregistré par chaque fonction. Un clic sur une carte ouvre le **Journal** filtré sur cette fonction. Aucune animation ne simule un traitement.

L’onglet **Le bureau** montre le même journal en pixel art : l’orchestratrice, les 7 fonctions, le juge et le contrôleur humain autour de 3 tables de 6 places. Chaque événement du journal devient un geste : le dossier passe de main en main dans l’ordre des étapes, une bulle dit ce qui s’est passé, le tableau blanc porte un post-it par dossier et l’orchestratrice présente le bilan du lot. L’animation suit les événements en direct, y compris pendant un run workflows lancé dans un terminal. **Rejouer le dernier lot** refait le parcours étape par étape (vitesse ×1, ×2 ou ×4, pause). Sans événement, le bureau attend : rien n’y est inventé.

Chaque bulle porte une étiquette **code**, **Pi** ou **humain**. Quand Pi agit (la note de l’analyse ou l’avis du juge), le personnage a un halo violet, l’étiquette ✦ Pi et son ordinateur s’allume. Quand c’est un run workflows qui enchaîne les étapes, l’écran de l’orchestratrice affiche `>_` et un trait part vers la fonction avec le type d’étape : **sh** (commande), **agent** (Pi) ou **input** (question à l’humain). Pendant ce run, l’armoire devient le **host harness** : il garde le run en vie (écran « pause » pendant une question à l’humain) et ouvre une session pour chaque agent Pi. Pour une étape agent, on voit la chaîne complète : un trait turquoise de workflows vers harness, puis un trait violet « session harness » de harness vers la fonction où Pi travaille. Le bandeau en bas du bureau dit qui pilote l’étape et qui agit. Le panneau « Comment lire » explique F002, DOS-F002, v1, PO-002, REC-002 et S02. Ces informations viennent de la colonne `source` du journal, aussi visible dans l’onglet **Journal**.

Des captures du parcours réel sont dans `docs/captures/`.

## 3. Mode Pi réel (facultatif)

| # | Étape |
|---|---|
| 1 | Installer Pi et se connecter à un fournisseur (voir la documentation de Pi) |
| 2 | Trouver l’identifiant exact du modèle : `pi --list-models` |
| 3 | Dans l’application : **Mode Pi réel** → **configurer** → commande `pi`, fournisseur, modèle → **Vérifier Pi** |
| 4 | Dossiers → **DOS-F002** → **Expliquer cet écart avec Pi** |
| 5 | Lire le résultat dans le dossier, puis dans **Journal → Vue technique · appels Pi** (version, modèle, durée, lancements, jetons, coût ou « non disponible ») |

**Avec un abonnement Claude, par l’extension pi-claude-code.** L’extension [earendil-works/pi-claude-code](https://github.com/earendil-works/pi-claude-code), publiée par l’équipe de Pi, fait passer chaque requête par le vrai Claude Code (`claude -p`), l’outil officiel d’Anthropic. L’usage compte dans les limites de l’abonnement Claude Pro ou Max connecté à Claude Code, au lieu du `/login` de Pi. Éviter les extensions qui imitent le trafic de Claude Code sans lancer le vrai `claude`.

| # | Étape |
|---|---|
| 1 | Installer Claude Code : `npm install -g @anthropic-ai/claude-code` |
| 2 | Se connecter avec le compte de l’organisation : `claude auth login` (vérifier avec `claude auth status`) |
| 3 | Installer l’extension : `pi install https://github.com/earendil-works/pi-claude-code` |
| 4 | `pi`, puis `/claude-code-status` : l’installation et la connexion doivent être bonnes |
| 5 | `pi --list-models claude` : noter le fournisseur et l’identifiant du modèle du fournisseur « Claude Code Subscription (Experimental) » |
| 6 | Dans l’application, panneau Pi : ce **Fournisseur** et ce **Modèle**, et **Extension** = `~/.pi/agent/git/github.com/earendil-works/pi-claude-code`, le dossier cloné par l’étape 3 |

L’application lance toujours Pi avec `--no-extensions`. Seule l’extension indiquée est chargée, par `--extension <source>`. Un chemin en `~/…` est développé par l’application. Une source `git:github.com/earendil-works/pi-claude-code` marche aussi, mais Pi la réinstalle dans un dossier temporaire à chaque appel. Le run workflows (section 8) n’a pas besoin de ce réglage : les sessions du run utilisent les fournisseurs que les paquets installés dans Pi déclarent, donc `--agents 'analyse=<fournisseur>/<modèle>,juge=<fournisseur>/<modèle>'` suffit. Un hôte harness déjà lancé ne voit l’extension qu’après son redémarrage.

L’extension refuse de tourner si l’environnement définit une clé d’API, un proxy ou une redirection Bedrock, Vertex ou Foundry pour Claude Code (par exemple `ANTHROPIC_API_KEY` : la retirer avec `unset ANTHROPIC_API_KEY`). Son README prévient que son avenir est incertain : si Anthropic change la facturation de `claude -p`, elle peut coûter plus ou cesser de marcher.

Commande construite par l’adaptateur (`cellule/adapters/pi_cli.py`). Seules les options présentes dans `pi --help` sur le poste sont utilisées :

```
pi --mode json --no-tools --no-session --no-extensions --no-skills --no-prompt-templates
   --no-context-files --no-approve [--extension <source>] --provider <fournisseur> --model <modèle>
   --system-prompt "<rôle Analyse des écarts>" -- "<données du dossier + résultats calculés>"
```

| Règle | Mise en œuvre |
|---|---|
| Contexte borné | Pi tourne dans un dossier temporaire vide, sans outils ni fichiers de contexte. Il ne reçoit que la facture et les résultats calculés, jamais `evaluation/` ni le document de passation |
| Une demande à la fois | Verrou côté serveur. L’état « en cours » est enregistré en base |
| Délai et relances | 60 s au total, 2 lancements au plus par clic. Les relances internes de Pi (`auto_retry_start`) sont comptées et affichées |
| Lecture du flux | Le dernier `message_end` de l’assistant fait foi, avec `stopReason = "stop"`. `agent_settled` ne doit pas être interrompu. Le code de sortie seul ne suffit pas |
| Validation de la note | Contrat `schemas/reponse-agent.schema.json`, preuves existantes, montants et quantités identiques aux calculs, devise EUR, aucune autorisation de paiement. Sinon la note est **rejetée** |
| Séparation | La note Pi est affichée à part, comme aide à relire. Elle ne modifie jamais le statut ni les montants |
| En cas d’échec | L’erreur est affichée et le résultat des règles reste la référence. Le bouton « Explication par règles » reste disponible |

## 4. Tests

```
python3 -m unittest discover -s tests -v
```

| Fichier | Ce qui est vérifié |
|---|---|
| `tests/test_regles.py` | Les 6 dossiers contre `evaluation/resultats-attendus.json`, preuves résolues dans les sources, F002 conforme à l’exemple, données invalides bloquées, sortie sans preuve refusée, anomalies multiples conservées |
| `tests/test_workflow.py` | SQLite, décisions et leurs règles, reprise F005 contre `evaluation/resultats-attendus-reprise-f005.json`, réimport sans doublon, document différent de même clé, redémarrage, export, remise à zéro |
| `tests/test_pi.py` | Adaptateur Pi avec une **fausse** commande `pi` : détection, isolement, notes valides, rejetées ou en erreur, délai, 2 lancements au plus |
| `tests/test_serveur.py` | Le parcours de 5 minutes par l’API HTTP, plus le mode Pi avec la fausse commande |
| `tests/test_run_workflows.py` | Mode workflows : commandes de `cellule_cli.py`, juge et score, script du run simulé avec et sans agent, juge exigeant (réécriture au tour 2), note fausse rejetée deux fois, `--ia` refusé à côté de `evaluation/` |
| `tests/test_bureau.py` | Onglet « Le bureau » : chaque événement d’un vrai journal (run `--ia` simulé, réimport, revue) a son personnage et sa bulle, chaque dossier suit l’ordre 01 → 07, le tableau blanc finit dans l’état des dossiers de l’app (logique testée avec Node, `tests/test_bureau.mjs`) |
| `tests/test_public.py` | Version en ligne : une démo par visiteur, mode Pi refusé, cookie invalide remplacé, démos expirées effacées |
| `tests/e2e_navigateur.py` | Facultatif : le parcours cliqué dans Chrome avec Playwright, avec des captures |

## 5. Organisation du code

| Fichier | Rôle |
|---|---|
| `app.py` | Point d’entrée : lance le serveur local |
| `cellule/rules.py` | Les 5 fonctions de contrôle, pures et déterministes : lecture, référentiel, rapprochement, cohérence, analyse des écarts |
| `cellule/validation.py` | Validateurs des deux contrats de sortie et vérification des chiffres cités |
| `cellule/agents.py` | Catalogue des 7 fonctions et note d’explication par règles |
| `cellule/workflow.py` | Orchestrateur : import, contrôles, versions, revue humaine, reprise, réimport, export, événements |
| `cellule/storage.py` | Schéma SQLite |
| `cellule/adapters/pi_cli.py` | Adaptateur Pi, distinct et facultatif |
| `cellule/server.py` | API JSON et fichiers de la page |
| `web/` | La page : HTML, CSS et JavaScript, sans framework |
| `web/bureau.js`, `web/bureau/` | L’onglet « Le bureau » : lecture du journal et dessin, images du bureau et des personnages |
| `outils/bureau/` | Le dessin du bureau et la planche des personnages qui produisent `web/bureau/` (`python3 outils/bureau/dessin.py`, pas nécessaire pour lancer l’app) |
| `donnees/` | Le jeu fictif et le complément F005 |
| `schemas/` | Contrats de sortie |
| `evaluation/` | Oracles : utilisés **uniquement** par les tests, jamais transmis à Pi |

| Notion du workflow | Champ | Valeurs |
|---|---|---|
| Exécution | `analyses.execution_status` | A_TRAITER, EN_COURS, TERMINE, BLOQUE |
| Résultat métier | `analyses.proposed_status` | RAPPROCHE_SANS_ECART_DETECTE, ECART_A_EXAMINER, DOUBLON_POTENTIEL_A_EXAMINER, A_COMPLETER |
| Revue humaine | `analyses.review_status` + table `reviews` | A_REVOIR, EN_ATTENTE_COMPLEMENT, REVUE_ENREGISTREE |
| Origine d’une étape | `events.source` | `app <route>` (bouton de la page), `workflows <commande>` (run workflows), `terminal <commande>`, vide pour les événements d’avant cette colonne |

## 6. Bilan

**Réalisé**

| Élément | État |
|---|---|
| Moteur de règles et contrat de résultat | Fait |
| Persistance SQLite, événements, versions, revue, reprise F005, réimport, export | Fait |
| Interface 4 vues (Vue cellule, Le bureau, Dossiers, Journal), style corporate | Fait |
| Adaptateur Pi distinct, avec états et erreurs | Fait, sans appel réel |
| Écart avec la passation | **Pas de Streamlit**, à la demande de la porteuse du projet : serveur Python standard et page web. Aucune installation nécessaire |

**Testé (le 25/11/2026, sous Linux)**

| Vérification | Résultat |
|---|---|
| 67 tests `unittest` | OK sous Python 3.11, 3.12 et 3.13 (dont 4 pour la version en ligne et 8 pour le mode workflows) |
| Lot initial | 6 dossiers, 10 850 € HT, 2 sans écart et 4 à examiner ou compléter, identique à l’oracle |
| Exactitude | F002 : 200 € · F003 : 10 unités et 600 € · F004 : potentiel · F005 : à compléter |
| Reprise F005 | Même dossier, v2, v1 conservée, 3 sans écart et 3 à examiner, identique à l’oracle |
| Réimport F001 | Aucun dossier, analyse ni décision créés |
| Persistance | État identique après fermeture et réouverture de la base |
| Parcours dans le navigateur | Les 6 étapes cliquées dans Chrome 153 (Playwright 1.63), aucune erreur console |
| Mode Pi | Seulement avec une **fausse** commande `pi` qui imite le flux JSONL documenté |

**Reste à faire**

| Point | Détail |
|---|---|
| Appel Pi réel | Pi n’était pas installé ici : aucun appel réel effectué. À faire sur F002, en notant version, modèle, durée et résultat |
| macOS et Windows | Non testés directement. Sous Windows, l’appel de `pi.cmd` avec un long prompt n’est pas vérifié |
| Python 3.9 et 3.10 | Code écrit pour être compatible, mais non testé |
| Relances internes de Pi | Comptées, mais impossibles à limiter : aucune option de la ligne de commande ne le permet |
| Mesure de performance | Les 6 exemples servent au développement. Ils ne mesurent pas une performance de production et aucun gain de temps n’est annoncé |
| TermLoop | Non intégré : ce n’est pas une dépendance de la démo |
| Run workflows réel | Script et commandes testés avec un simulateur. À vérifier sur le PC : `workflows check controle-factures`, puis un run sans `--ia` (section 8) |

## 7. Version en ligne à partager (Google Cloud Run)

La même application, publiée sur une adresse https. Chaque visiteur a **sa propre démo** (repérée par un cookie) et ne voit pas les clics des autres. Le **mode Pi est désactivé** en ligne. L’image ne contient ni `evaluation/` ni les tests.

| # | Étape |
|---|---|
| 1 | Ouvrir **Cloud Shell** depuis la console Google Cloud (rien à installer sur le poste) |
| 2 | Choisir le projet : `gcloud config set project <ID_DU_PROJET>` (facturation activée) |
| 3 | Téléverser le zip (menu ⋮ de Cloud Shell → Importer), puis `unzip cellule-agents-metiers.zip && cd cellule-agents-metiers` |
| 4 | Activer les services : `gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com` |
| 5 | Déployer : `gcloud run deploy cellule-demo --source . --region europe-west1 --allow-unauthenticated --max-instances 1 --memory 512Mi`. Répondre `Y` s’il propose de créer un dépôt Artifact Registry |
| 6 | Copier l’adresse `https://cellule-demo-….run.app` affichée à la fin : c’est le lien à partager |

| Point | Détail |
|---|---|
| `--max-instances 1` | Garde toutes les démos sur la même instance. Sinon un visiteur pourrait perdre sa démo en changeant d’instance |
| Mise en veille | Sans visite pendant un moment, Cloud Run arrête l’instance : les démos en cours sont effacées et repartent de zéro |
| Durée | Une démo inactive depuis 4 heures est effacée. 200 démos au plus en même temps |
| Accès public | `--allow-unauthenticated` rend le lien ouvert à toute personne qui l’a. Les données sont fictives. Une organisation Google Cloud peut interdire cet accès public : utiliser alors un projet personnel |
| Arrêter | `gcloud run services delete cellule-demo --region europe-west1` |

Tester la version en ligne sur son poste : `python3 app.py --public --insecure-cookie --port 8080`, puis ouvrir `http://127.0.0.1:8080`.

## 8. Mode harness + workflows : le run « controle-factures »

La même cellule, pilotée par un **run workflows** qui tourne dans le **host harness**. Le run est durable : il se met en pause à chaque décision humaine, survit à une fermeture du terminal et reprend là où il s’est arrêté. La page web lit la même base et montre tout en direct.

| Pièce | Rôle dans la démo |
|---|---|
| `.workflows/scripts/controle-factures.js` | Le script du run : contrôles, analyse des écarts, décisions, reprise de F005 |
| `cellule_cli.py` | Les commandes que le run appelle avec `sh` : les règles Python restent la référence |
| workflows | `workflows controle-factures` lance le run, `list`, `show`, `log` le suivent, `resume --answer` le reprend |
| harness | Le host garde le run et, avec `--ia`, les sessions des agents `analyse` et `juge` : `harness list`, `harness attach` |
| La page | `python3 app.py` : dossiers, notes, décisions et journal du run |

| Le run | Fonction de la cellule |
|---|---|
| `charger` | 01 Lecture et qualification |
| `controler` | 02 à 04 Référentiel, rapprochement, cohérence |
| note par règles, ou avec `--ia` : agent `analyse`, puis l’app, puis agent `juge` | 05 Analyse des écarts. L’app vérifie les chiffres, le juge note la qualité sur 5 critères. Sous 4 sur 5, ou si l’app rejette la note, l’agent la réécrit une fois |
| `input()` : une question par écart | 06 Circuit de validation. Réponses : `demander …`, `accepter <raison>`, `valider` |
| `input()` pour F005, puis reprise | Pièces manquantes : v2 créée, v1 conservée |
| `bilan` | 07 Traçabilité et pilotage |

### Installer sur un PC Windows (une fois)

Les commandes de workflows lancent `sh` : il faut Linux, donc WSL.

| # | Étape |
|---|---|
| 1 | PowerShell en administrateur : `wsl --install`, puis redémarrer. Sur un poste géré, les droits d’administration peuvent être nécessaires |
| 2 | Dans Ubuntu : installer Node.js 22.19 ou plus, par exemple avec nvm. Python 3 et Git sont déjà là |
| 3 | Installer Pi : `npm install -g @earendil-works/pi-coding-agent` |
| 4 | Brancher un modèle. Avec l’abonnement Claude de l’organisation : l’extension pi-claude-code (section 3). Avec `/login` dans Pi et un abonnement Claude Pro, la documentation de Pi indique que l’usage passe par l’« extra usage » de claude.ai, facturé au jeton. Sinon, une clé `ANTHROPIC_API_KEY` de la console |
| 5 | `pi install npm:@vzlentin/pi-workflows` : installe workflows et harness |
| 6 | Ajouter à `~/.bashrc` : `export PATH="$PATH:$HOME/.pi/agent/npm/node_modules/.bin"`, puis ouvrir un nouveau terminal |
| 7 | Copier l’app côté Linux : `cp -r /mnt/c/Users/<vous>/Downloads/cellule-agents-metiers ~/` |
| 8 | Vérifier : `cd ~/cellule-agents-metiers && workflows check controle-factures` doit afficher `ok controle-factures` |

### Lancer la démo

| Terminal | Commande | On voit |
|---|---|---|
| 1 | `cd ~/cellule-agents-metiers && python3 app.py --no-browser` | La page sur `http://127.0.0.1:8765`, ouverte dans le navigateur Windows |
| 2 | `cd ~/cellule-agents-metiers && workflows controle-factures --auteur Laure` | Les étapes du run, puis une question par écart. Répondre dans le terminal |
| navigateur | Onglet **Le bureau** pendant le run | Le dossier passe de fonction en fonction en direct, puis l’humain reçoit chaque dossier quand on répond dans le terminal |
| 2 | Fermer le terminal pendant une question, puis `workflows list` et `workflows resume <run-id> --answer "reçues"` | Le run reprend là où il s’était arrêté |
| 2 | `workflows show <run-id>` ou `workflows log <run-id>` | Les étapes et chaque appel du run |

Sans `--ia`, le script n’appelle aucun modèle : les notes viennent des règles.

**Avec l’agent (`--ia`).** Dans un run workflows, l’agent a des outils et pourrait lire les fichiers du dossier. Le script refuse donc `--ia` à côté de `evaluation/`. Lancer depuis une copie sans résultats attendus ni tests :

```
python3 cellule_cli.py copie-demo ~/cellule-demo
cd ~/cellule-demo && python3 app.py --no-browser          # terminal 1
cd ~/cellule-demo && workflows controle-factures --ia --auteur Laure --agents 'analyse=<fournisseur>/<modèle>,juge=<fournisseur>/<modèle>'   # terminal 2, valeurs de pi --list-models
harness list && harness attach <handle>                   # terminal 3 : voir un agent au travail
```

Choisir `<modèle>` dans `pi --list-models`. Un petit modèle suffit pour rédiger et juger 3 notes.

| Étape pour chaque écart | Qui | Appels de modèle |
|---|---|---|
| Écrire la note | agent `analyse` | 1 |
| Vérifier chiffres, preuves, devise | l’app, avec des règles | 0 |
| Noter la note : preuves, clarté, action, prudence, concision | agent `juge`, une autre session | 1 |
| Sous 4 sur 5, ou note rejetée par l’app : réécrire une fois avec les remarques, puis rejuger | agents `analyse` et `juge` | 0 à 2 |

Pour les 3 écarts : de 6 appels si tout passe du premier coup à 12 si tout est réécrit. Ni la note ni le juge ne changent le statut ou les montants. La page affiche la note, son tour et l’avis du juge critère par critère.

**Remise à zéro** entre deux démos : le bouton de la page, ou supprimer `var/cellule-demo.sqlite`.

**Testé ici** : `cellule_cli.py` et le script, exécutés par `tests/simuler_workflow.mjs` avec `sh` réel et un agent et des réponses simulés (`tests/test_run_workflows.py`). **Pas testé ici** : le vrai run dans workflows et harness, ni Pi, impossibles à installer sur ce poste. Faire l’étape 8 puis un run sans `--ia` avant la démo.

