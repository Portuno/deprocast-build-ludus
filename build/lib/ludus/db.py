"""Persistencia en SQLite. El registro de auditoría es append-only y encadenado por hash."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .models import Channel, Persona

SCHEMA = """
CREATE TABLE IF NOT EXISTS personas (
    id TEXT PRIMARY KEY, data TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS briefs (
    id TEXT PRIMARY KEY, persona_id TEXT NOT NULL, event TEXT NOT NULL,
    brief TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS drafts (
    id TEXT PRIMARY KEY, brief_id TEXT NOT NULL, persona_id TEXT NOT NULL,
    channel TEXT NOT NULL, mode TEXT NOT NULL, status TEXT NOT NULL,
    body TEXT NOT NULL, verdict TEXT NOT NULL, reply_to TEXT,
    created_at TEXT NOT NULL, expires_at TEXT, decided_by TEXT, feedback TEXT,
    human_label TEXT, external_ids TEXT, published_at TEXT
);
CREATE TABLE IF NOT EXISTS audit (
    seq INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, actor TEXT NOT NULL,
    action TEXT NOT NULL, ref TEXT, payload TEXT NOT NULL,
    prev_hash TEXT NOT NULL, hash TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS usage (
    persona_id TEXT NOT NULL, day TEXT NOT NULL, tokens INTEGER NOT NULL,
    PRIMARY KEY (persona_id, day)
);
CREATE TABLE IF NOT EXISTS flags (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit
    BEGIN SELECT RAISE(ABORT, 'audit es append-only'); END;
CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit
    BEGIN SELECT RAISE(ABORT, 'audit es append-only'); END;
"""

# Estados de un borrador
SHADOWED = "shadowed"          # generado en SHADOW, nunca se publica
PENDING = "pending_review"     # espera decisión humana
APPROVED_MANUAL = "ready_manual"  # aprobado, sin driver: lo publica una persona a mano
PUBLISHED = "published"
REJECTED = "rejected"
EXPIRED = "expired"
FAILED = "failed"
RETRACTED = "retracted"


def now() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds")


class Store:
    def __init__(self, path: Path | str):
        self.conn = sqlite3.connect(str(path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        cols = {r["name"] for r in self.conn.execute("PRAGMA table_info(drafts)")}
        if "media" not in cols:  # migración: imagen o vídeo asociado al borrador
            self.conn.execute("ALTER TABLE drafts ADD COLUMN media TEXT")
            self.conn.commit()

    # ---------- personajes ----------
    def upsert_persona(self, p: Persona) -> None:
        self.conn.execute(
            "INSERT INTO personas(id, data, updated_at) VALUES(?,?,?) "
            "ON CONFLICT(id) DO UPDATE SET data=excluded.data, updated_at=excluded.updated_at",
            (p.id, p.model_dump_json(), iso(now())),
        )
        self.conn.commit()

    def get_persona(self, pid: str) -> Persona | None:
        row = self.conn.execute("SELECT data FROM personas WHERE id=?", (pid,)).fetchone()
        return Persona.model_validate_json(row["data"]) if row else None

    def list_personas(self) -> list[Persona]:
        rows = self.conn.execute("SELECT data FROM personas ORDER BY id").fetchall()
        return [Persona.model_validate_json(r["data"]) for r in rows]

    def roster_handles(self, channel: Channel) -> set[str]:
        """Handles de todos los personajes de Ludus en un canal (para bloquear interacción cruzada)."""
        out = set()
        for p in self.list_personas():
            cfg = p.channels.get(channel)
            if cfg and cfg.handle:
                out.add(cfg.handle.lower().lstrip("@"))
        return out

    # ---------- briefs y borradores ----------
    def save_brief(self, persona_id: str, event: dict, brief: dict) -> str:
        bid = uuid.uuid4().hex[:12]
        self.conn.execute(
            "INSERT INTO briefs VALUES(?,?,?,?,?)",
            (bid, persona_id, json.dumps(event), json.dumps(brief), iso(now())),
        )
        self.conn.commit()
        return bid

    def save_draft(self, *, brief_id: str, persona_id: str, channel: str, mode: str,
                   status: str, body: list[str], verdict: dict, reply_to: dict | None,
                   ttl_hours: int | None = None, media: dict | None = None) -> str:
        did = uuid.uuid4().hex[:12]
        expires = iso(now() + timedelta(hours=ttl_hours)) if ttl_hours else None
        self.conn.execute(
            "INSERT INTO drafts(id, brief_id, persona_id, channel, mode, status, body, verdict,"
            " reply_to, created_at, expires_at, media) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (did, brief_id, persona_id, channel, mode, status, json.dumps(body),
             json.dumps(verdict), json.dumps(reply_to) if reply_to else None,
             iso(now()), expires, json.dumps(media) if media else None),
        )
        self.conn.commit()
        return did

    def get_draft(self, did: str) -> dict | None:
        row = self.conn.execute("SELECT * FROM drafts WHERE id=?", (did,)).fetchone()
        return _draft_row(row) if row else None

    def update_draft(self, did: str, **fields: Any) -> None:
        for k in ("body", "external_ids"):
            if k in fields and not isinstance(fields[k], str):
                fields[k] = json.dumps(fields[k])
        sets = ", ".join(f"{k}=?" for k in fields)
        self.conn.execute(f"UPDATE drafts SET {sets} WHERE id=?", (*fields.values(), did))
        self.conn.commit()

    def list_drafts(self, status: str | None = None, persona_id: str | None = None,
                    limit: int = 100) -> list[dict]:
        q, args = "SELECT * FROM drafts WHERE 1=1", []
        if status:
            q += " AND status=?"; args.append(status)
        if persona_id:
            q += " AND persona_id=?"; args.append(persona_id)
        q += " ORDER BY created_at DESC LIMIT ?"; args.append(limit)
        return [_draft_row(r) for r in self.conn.execute(q, args).fetchall()]

    def expire_reviews(self) -> list[str]:
        rows = self.conn.execute(
            "SELECT id FROM drafts WHERE status=? AND expires_at IS NOT NULL AND expires_at < ?",
            (PENDING, iso(now())),
        ).fetchall()
        ids = [r["id"] for r in rows]
        for did in ids:
            self.update_draft(did, status=EXPIRED)
            self.audit("sistema", "review_expired", did, {})
        return ids

    def recent_bodies(self, persona_id: str, channel: str, n: int = 20) -> list[str]:
        rows = self.conn.execute(
            "SELECT body FROM drafts WHERE persona_id=? AND channel=? AND status IN (?,?,?)"
            " ORDER BY created_at DESC LIMIT ?",
            (persona_id, channel, PUBLISHED, APPROVED_MANUAL, SHADOWED, n),
        ).fetchall()
        return ["\n".join(json.loads(r["body"])) for r in rows]

    def published_today(self, persona_id: str, channel: str, respuestas: bool | None = None) -> int:
        """Lo publicado hoy en ese canal: todo, solo posteos (respuestas=False) o solo respuestas (True)."""
        day = now().date().isoformat()
        tipo = "" if respuestas is None else " AND reply_to IS NOT NULL" if respuestas else " AND reply_to IS NULL"
        row = self.conn.execute(
            "SELECT COUNT(*) c FROM drafts WHERE persona_id=? AND channel=? AND status IN (?,?)"
            " AND substr(published_at,1,10)=?" + tipo,
            (persona_id, channel, PUBLISHED, APPROVED_MANUAL, day),
        ).fetchone()
        return row["c"]

    # ---------- consumo de tokens ----------
    def tokens_today(self, persona_id: str) -> int:
        row = self.conn.execute(
            "SELECT tokens FROM usage WHERE persona_id=? AND day=?",
            (persona_id, now().date().isoformat()),
        ).fetchone()
        return row["tokens"] if row else 0

    def add_tokens(self, persona_id: str, tokens: int) -> None:
        self.conn.execute(
            "INSERT INTO usage VALUES(?,?,?) ON CONFLICT(persona_id, day)"
            " DO UPDATE SET tokens = tokens + excluded.tokens",
            (persona_id, now().date().isoformat(), tokens),
        )
        self.conn.commit()

    # ---------- flags (kill switch) ----------
    def get_flag(self, key: str) -> str | None:
        row = self.conn.execute("SELECT value FROM flags WHERE key=?", (key,)).fetchone()
        return row["value"] if row else None

    def set_flag(self, key: str, value: str) -> None:
        self.conn.execute(
            "INSERT INTO flags VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )
        self.conn.commit()

    def killed(self) -> bool:
        return self.get_flag("kill_switch") == "on"

    # ---------- auditoría ----------
    def audit(self, actor: str, action: str, ref: str | None, payload: dict) -> None:
        last = self.conn.execute("SELECT hash FROM audit ORDER BY seq DESC LIMIT 1").fetchone()
        prev = last["hash"] if last else "genesis"
        ts = iso(now())
        body = json.dumps(payload, sort_keys=True, ensure_ascii=False)
        h = hashlib.sha256(f"{prev}|{ts}|{actor}|{action}|{ref}|{body}".encode()).hexdigest()
        self.conn.execute(
            "INSERT INTO audit(ts, actor, action, ref, payload, prev_hash, hash) VALUES(?,?,?,?,?,?,?)",
            (ts, actor, action, ref, body, prev, h),
        )
        self.conn.commit()

    def audit_log(self, limit: int = 200) -> list[dict]:
        rows = self.conn.execute("SELECT * FROM audit ORDER BY seq DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) | {"payload": json.loads(r["payload"])} for r in rows]

    def verify_audit(self) -> bool:
        prev = "genesis"
        for r in self.conn.execute("SELECT * FROM audit ORDER BY seq").fetchall():
            h = hashlib.sha256(
                f"{prev}|{r['ts']}|{r['actor']}|{r['action']}|{r['ref']}|{r['payload']}".encode()
            ).hexdigest()
            if r["prev_hash"] != prev or r["hash"] != h:
                return False
            prev = h
        return True


def _draft_row(row: sqlite3.Row) -> dict:
    d = dict(row)
    d["body"] = json.loads(d["body"])
    d["verdict"] = json.loads(d["verdict"])
    d["reply_to"] = json.loads(d["reply_to"]) if d["reply_to"] else None
    d["external_ids"] = json.loads(d["external_ids"]) if d["external_ids"] else []
    d["media"] = json.loads(d["media"]) if d.get("media") else None
    return d
