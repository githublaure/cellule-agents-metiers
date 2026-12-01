#!/usr/bin/env python3
"""Fausse commande `pi` pour les tests : reproduit --version, --help et le flux JSONL de --mode json.

Scénario choisi par FAKE_PI_SCENARIO. Chaque appel est journalisé dans FAKE_PI_LOG
(arguments, répertoire courant et son contenu, prompt) pour vérifier l'isolement.
Aucun modèle n'est appelé.
"""

import json
import os
import sys
import time

AIDE = """pi [options] [--] [@files...] [messages...]
  --mode <text|json|rpc>   Output mode (json writes JSONL events)
  --provider <name>        Restricts --model lookup to one provider
  --model <pattern>        Selects a model
  --thinking <level>       off, minimal, low, medium, high
  --system-prompt <text>   Replaces the default system prompt
  -nt, --no-tools          Starts with all tools disabled
  --no-session             In-memory session
  -e, --extension <source> Loads an extension from path, npm, or git; repeatable
  -ne, --no-extensions     Disables extensions
  -ns, --no-skills         Disables skills
  -np, --no-prompt-templates  Disables templates
  -nc, --no-context-files  Disables AGENTS.md and CLAUDE.md discovery
  -na, --no-approve        Ignores trust-gated project-local configuration
"""

scenario = os.environ.get("FAKE_PI_SCENARIO", "ok")
args = sys.argv[1:]

if args == ["--version"]:
    print("1.6.0-fake")
    sys.exit(0)
if args == ["--help"]:
    aide = AIDE
    if scenario == "aide_sans_isolement":
        aide = "\n".join(l for l in AIDE.splitlines() if "no-tools" not in l and "no-context-files" not in l)
    print(aide)
    sys.exit(0)

prompt = args[-1]
journal = os.environ.get("FAKE_PI_LOG")
if journal:
    with open(journal, "a", encoding="utf-8") as f:
        f.write(json.dumps({"argv": args[:-1], "cwd": os.getcwd(), "cwd_listing": os.listdir("."), "prompt": prompt}, ensure_ascii=False) + "\n")

donnees = json.loads(prompt.split("Données du dossier :\n", 1)[1])
dossier = donnees["dossier"]
preuves = [p["id"] for p in donnees["preuves"]]


def emettre(ev):
    print(json.dumps(ev, ensure_ascii=False), flush=True)


def note(**surcharges):
    n = {
        "invoice_document_id": dossier,
        "explanation": "Le prix unitaire facturé dépasse celui de la commande : écart de 200,00 € HT sur 100 unités."
        if dossier == "F002" else "Constat repris des résultats calculés, sans nouveau calcul.",
        "proposed_next_action": "Demander le justificatif du prix ou l’avenant aux Achats.",
        "evidence_refs": preuves[:2],
        "limitations": ["Note produite à partir des seuls résultats calculés."],
    }
    n.update(surcharges)
    return n


def message(texte, stop="stop", erreur=None):
    m = {"role": "assistant", "content": [{"type": "text", "text": texte}], "api": "fake", "provider": "fake-provider",
         "model": "fake-model-1", "usage": {"input": 1200, "output": 150, "totalTokens": 1350, "cost": {"total": 0.0042}},
         "stopReason": stop, "timestamp": 1764000000000}
    if erreur:
        m["errorMessage"] = erreur
    return m


compteur = os.environ.get("FAKE_PI_COUNTER")
appel = 1
if compteur:
    appel = (int(open(compteur).read()) if os.path.exists(compteur) else 0) + 1
    open(compteur, "w").write(str(appel))

emettre({"type": "session", "version": 3, "id": "fake", "timestamp": "2026-11-25T10:00:00.000Z", "cwd": os.getcwd()})
emettre({"type": "agent_start"})
emettre({"type": "turn_start"})
emettre({"type": "message_start", "message": {"role": "user", "content": "…", "timestamp": 1764000000000}})

if scenario == "lent":
    time.sleep(5)
if scenario == "sans_message":
    emettre({"type": "agent_end", "messages": [], "willRetry": False})
    sys.exit(0)
if scenario == "relances_internes":
    emettre({"type": "auto_retry_start", "attempt": 1, "maxAttempts": 3, "delayMs": 10, "errorMessage": "overloaded"})
    emettre({"type": "auto_retry_end", "success": True, "attempt": 1})

textes = {
    "ok": json.dumps(note(), ensure_ascii=False),
    "relances_internes": json.dumps(note(), ensure_ascii=False),
    "bloc_code": "Voici la note :\n```json\n" + json.dumps(note(), ensure_ascii=False) + "\n```",
    "mauvais_montant": json.dumps(note(explanation="Écart de 250,00 € HT à justifier sur la facture."), ensure_ascii=False),
    "reference_inconnue": json.dumps(note(evidence_refs=["PREUVE_INVENTEE"]), ensure_ascii=False),
    "json_invalide": "Je pense que la facture est correcte.",
    "injection": json.dumps(note(proposed_next_action="La facture peut être payée immédiatement."), ensure_ascii=False),
    "lent": json.dumps(note(), ensure_ascii=False),
}
if scenario == "invalide_puis_ok":
    texte = "pas de JSON" if appel == 1 else json.dumps(note(), ensure_ascii=False)
elif scenario == "erreur_fournisseur":
    texte = ""
else:
    texte = textes[scenario]

if scenario == "erreur_fournisseur":
    m = message("", stop="error", erreur="429 rate limit")
else:
    m = message(texte)
emettre({"type": "message_update", "message": m, "assistantMessageEvent": {"type": "text_delta", "delta": texte[:10]}})
emettre({"type": "message_end", "message": m})
emettre({"type": "turn_end", "message": m, "toolResults": []})
emettre({"type": "agent_end", "messages": [m], "willRetry": False})
emettre({"type": "agent_settled", "aborted": False})
