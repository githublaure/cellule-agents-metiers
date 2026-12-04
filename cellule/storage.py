"""Persistance SQLite : sources, dossiers, analyses versionnées, revues, associations, notes, événements."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS imports (
  import_id TEXT PRIMARY KEY,
  kind TEXT NOT NULL,                 -- lot | reimport | complement
  file_name TEXT NOT NULL,
  file_hash TEXT NOT NULL,
  dataset_id TEXT,
  imported_at TEXT NOT NULL,
  summary_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sources (
  source_pk INTEGER PRIMARY KEY AUTOINCREMENT,
  document_id TEXT NOT NULL,
  document_type TEXT NOT NULL,
  content_json TEXT NOT NULL,
  content_hash TEXT NOT NULL,
  import_id TEXT NOT NULL REFERENCES imports(import_id),
  received_at TEXT NOT NULL,
  UNIQUE (document_id, content_hash)
);
CREATE TABLE IF NOT EXISTS cases (
  case_id TEXT PRIMARY KEY,
  invoice_document_id TEXT NOT NULL,
  invoice_source_pk INTEGER NOT NULL UNIQUE REFERENCES sources(source_pk),
  supplier_id TEXT,
  business_key TEXT NOT NULL,
  total_ht_minor INTEGER NOT NULL,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS analyses (
  analysis_id TEXT PRIMARY KEY,
  case_id TEXT NOT NULL REFERENCES cases(case_id),
  version INTEGER NOT NULL,
  trigger TEXT NOT NULL,              -- controle | reprise
  execution_status TEXT NOT NULL,     -- A_TRAITER | EN_COURS | TERMINE | BLOQUE
  proposed_status TEXT,               -- résultat métier (NULL si bloqué)
  review_status TEXT NOT NULL,        -- A_REVOIR | EN_ATTENTE_COMPLEMENT | REVUE_ENREGISTREE
  result_json TEXT,
  input_hash TEXT NOT NULL,
  input_refs_json TEXT NOT NULL,      -- source_id -> empreinte du contenu
  input_snapshot_json TEXT NOT NULL,  -- contenus utilisés : les preuves restent relisibles
  rules_version TEXT NOT NULL,
  error TEXT,
  created_at TEXT NOT NULL,
  finished_at TEXT,
  UNIQUE (case_id, version)
);
CREATE TABLE IF NOT EXISTS reviews (
  review_pk INTEGER PRIMARY KEY AUTOINCREMENT,
  case_id TEXT NOT NULL REFERENCES cases(case_id),
  analysis_id TEXT NOT NULL REFERENCES analyses(analysis_id),
  action TEXT NOT NULL,               -- DEMANDER_PIECE | ACCEPTER_ECART | REVUE_SANS_ECART
  comment TEXT,
  author TEXT NOT NULL,
  draft_request TEXT,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS associations (
  association_id TEXT PRIMARY KEY,
  invoice_document_id TEXT NOT NULL,
  purchase_order_document_id TEXT NOT NULL,
  goods_receipt_ids_json TEXT NOT NULL,
  status TEXT NOT NULL,               -- PROPOSED | CONFIRMED
  reason TEXT,
  proposal_source_pk INTEGER REFERENCES sources(source_pk),
  proposed_at TEXT NOT NULL,
  confirmed_by TEXT,
  confirmed_at TEXT
);
CREATE TABLE IF NOT EXISTS notes (
  note_pk INTEGER PRIMARY KEY AUTOINCREMENT,
  case_id TEXT NOT NULL REFERENCES cases(case_id),
  analysis_id TEXT NOT NULL REFERENCES analyses(analysis_id),
  mode TEXT NOT NULL,                 -- REGLES | PI
  status TEXT NOT NULL,               -- OK | REJETEE | ERREUR | EN_COURS
  content_json TEXT,
  errors_json TEXT,
  meta_json TEXT,
  created_at TEXT NOT NULL,
  finished_at TEXT
);
CREATE TABLE IF NOT EXISTS jugements (
  jugement_pk INTEGER PRIMARY KEY AUTOINCREMENT,
  note_pk INTEGER NOT NULL REFERENCES notes(note_pk),
  case_id TEXT NOT NULL REFERENCES cases(case_id),
  tour INTEGER NOT NULL,
  score REAL NOT NULL,                -- part des critères à « oui », de 0 à 1
  passe INTEGER NOT NULL,             -- 1 si score >= seuil
  reponses_json TEXT NOT NULL,
  meta_json TEXT,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
  event_pk INTEGER PRIMARY KEY AUTOINCREMENT,
  at TEXT NOT NULL,
  case_id TEXT,
  analysis_id TEXT,
  analysis_version INTEGER,
  function_id TEXT NOT NULL,
  actor TEXT NOT NULL,
  action TEXT NOT NULL,
  status TEXT NOT NULL,               -- OK | ATTENTION | BLOQUE | ERREUR | EN_ATTENTE | EN_COURS | NON_EXECUTEE | INFO
  detail TEXT,
  refs_json TEXT NOT NULL,
  mode TEXT NOT NULL,                 -- DETERMINISTE | PI | HUMAIN
  duration_ms REAL,
  source TEXT NOT NULL DEFAULT ''     -- qui a lancé l'étape : « app <route> », « workflows <commande> », « terminal <commande> », vide avant cette colonne
);
CREATE INDEX IF NOT EXISTS events_case ON events(case_id);
CREATE INDEX IF NOT EXISTS events_function ON events(function_id, event_pk);
"""

TABLES = ["events", "jugements", "notes", "reviews", "analyses", "associations", "cases", "sources", "imports", "meta"]


def maintenant() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def dumps(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True)


def loads(texte):
    return None if texte is None else json.loads(texte)


class Store:
    def __init__(self, chemin: str | Path):
        self.chemin = Path(chemin)
        self.chemin.parent.mkdir(parents=True, exist_ok=True)
        self.cx = sqlite3.connect(str(self.chemin), timeout=15, isolation_level=None, check_same_thread=False)
        self.cx.row_factory = sqlite3.Row
        self.cx.execute("PRAGMA foreign_keys = ON")
        self.cx.execute("PRAGMA journal_mode = WAL")
        self.cx.executescript(SCHEMA)
        self._migrer()

    def _migrer(self):
        """Bases créées avant la colonne events.source : on l'ajoute, vide pour les anciens événements (origine inconnue)."""
        colonnes = {r["name"] for r in self.cx.execute("PRAGMA table_info(events)")}
        if "source" not in colonnes:
            try:
                self.cx.execute("ALTER TABLE events ADD COLUMN source TEXT NOT NULL DEFAULT ''")
            except sqlite3.OperationalError as exc:      # ajoutée entre-temps par un autre processus
                if "duplicate column" not in str(exc):
                    raise

    def close(self):
        self.cx.close()

    # transactions explicites : une action = un bloc atomique
    def transaction(self):
        return _Transaction(self.cx)

    def un(self, sql, *params):
        return self.cx.execute(sql, params).fetchone()

    def tous(self, sql, *params):
        return self.cx.execute(sql, params).fetchall()

    def exec(self, sql, *params):
        return self.cx.execute(sql, params)

    # meta
    def lire_meta(self, cle, defaut=None):
        row = self.un("SELECT value FROM meta WHERE key = ?", cle)
        return loads(row["value"]) if row else defaut

    def ecrire_meta(self, cle, valeur):
        self.exec("INSERT INTO meta(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value", cle, dumps(valeur))

    def vider(self):
        with self.transaction():
            for t in TABLES:
                self.exec(f"DELETE FROM {t}")
            self.exec("DELETE FROM sqlite_sequence")


class _Transaction:
    def __init__(self, cx):
        self.cx = cx

    def __enter__(self):
        self.cx.execute("BEGIN IMMEDIATE")
        return self

    def __exit__(self, exc_type, exc, tb):
        self.cx.execute("ROLLBACK" if exc_type else "COMMIT")
        return False
