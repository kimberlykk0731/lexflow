"""Persistent, versioned case memory and a dependency-aware tool cache."""
from __future__ import annotations

import functools
import hashlib
import json
import sqlite3
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass, field, asdict
from pathlib import Path

from .config import corpus_version


def _synchronized(method):
    """Serialize access to the single sqlite connection across sessions.

    Different sessions may *run* in parallel; each database call is still
    short and protected, which avoids ``InterfaceError`` on the shared handle.
    """
    @functools.wraps(method)
    def wrapper(self, *args, **kwargs):
        with self._db_lock:
            return method(self, *args, **kwargs)
    return wrapper


@dataclass
class Fact:
    key: str
    value: object
    status: str = "user_stated"   # user_stated | documentary | verified | unknown
    source: str = "user"
    turn: int = 0
    revision: int = 0
    superseded_by: int | None = None
    precision: str = "day"

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class CaseState:
    session: str
    case_type: str = ""
    matter: str = ""
    claims: list[str] = field(default_factory=list)
    route: dict = field(default_factory=dict)
    facts: dict[str, Fact] = field(default_factory=dict)
    history: list[Fact] = field(default_factory=list)
    revision: int = 0
    asked: list[str] = field(default_factory=list)
    ask_counts: dict[str, int] = field(default_factory=dict)
    known_unknowns: list[str] = field(default_factory=list)
    deferred: list[str] = field(default_factory=list)
    last_analysis: dict | None = None
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)

    # -------------------------------------------------------------- facts
    def value(self, key: str, default=None):
        f = self.facts.get(key)
        return f.value if f and f.status != "superseded" else default

    def values(self) -> dict:
        return {k: f.value for k, f in self.facts.items()
                if f.superseded_by is None and f.value not in (None, "")}

    def superseded(self) -> list[Fact]:
        return [f for f in self.history if f.superseded_by is not None]

    def set_fact(self, key: str, value, status: str = "user_stated",
                 source: str = "user", turn: int = 0, overwrite: bool = True,
                 precision: str = "day") -> tuple[bool, list[str]]:
        """Set a fact. Returns (changed, list of invalidated fact keys)."""
        if value in (None, ""):
            return False, []
        old = self.facts.get(key)
        if old is not None and str(old.value) == str(value):
            if old.status == status:
                return False, []
            # same value: never downgrade provenance
            if old.status in ("documentary", "verified") and status == "user_stated":
                return False, []
        if old is not None and not overwrite:
            return False, []
        new_rev = self.revision + 1
        if old is not None:
            old.superseded_by = new_rev
            self.history.append(old)
        self.facts[key] = Fact(key=key, value=value, status=status, source=source,
                               turn=turn, revision=new_rev, precision=precision)
        self.revision = new_rev
        self.updated_at = time.time()
        return True, [key]

    def mark_unknown(self, key: str, turn: int = 0) -> bool:
        if key in self.facts and self.facts[key].status != "unknown":
            return False
        self.facts[key] = Fact(key=key, value="不清楚", status="unknown", turn=turn,
                               revision=self.revision)
        if key not in self.known_unknowns:
            self.known_unknowns.append(key)
        return True

    # -------------------------------------------------------------- serialisation
    def to_dict(self) -> dict:
        return {
            "session": self.session, "case_type": self.case_type,
            "matter": self.matter, "claims": self.claims, "route": self.route,
            "facts": {k: v.to_dict() for k, v in self.facts.items()},
            "history": [f.to_dict() for f in self.history],
            "revision": self.revision, "asked": self.asked,
            "ask_counts": self.ask_counts,
            "known_unknowns": self.known_unknowns,
            "deferred": self.deferred,
            "last_analysis": self.last_analysis,
            "created_at": self.created_at, "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "CaseState":
        st = cls(session=d["session"], case_type=d.get("case_type", ""),
                 matter=d.get("matter", ""), claims=d.get("claims", []),
                 route=d.get("route", {}),
                 revision=d.get("revision", 0), asked=d.get("asked", []),
                 ask_counts=d.get("ask_counts", {}),
                 known_unknowns=d.get("known_unknowns", []),
                 deferred=d.get("deferred", []),
                 last_analysis=d.get("last_analysis"),
                 created_at=d.get("created_at", time.time()),
                 updated_at=d.get("updated_at", time.time()))
        for k, v in d.get("facts", {}).items():
            st.facts[k] = Fact(**v)
        st.history = [Fact(**f) for f in d.get("history", [])]
        return st

    def fact_table(self) -> list[dict]:
        rows = []
        for f in sorted(self.facts.values(), key=lambda x: (-x.revision, x.key)):
            rows.append({"key": f.key, "value": f.value, "status": f.status,
                         "source": f.source, "turn": f.turn,
                         "revision": f.revision,
                         "precision": f.precision,
                         "superseded_by": f.superseded_by})
        return rows


class MemoryStore:
    """SQLite-backed session store plus a tool-result cache with dependencies."""

    def __init__(self, path: str | Path = ":memory:", cache: bool = True, memory: bool = True):
        self.path = str(path)
        self.use_cache = cache
        self.use_memory = memory
        if self.path != ":memory:":
            Path(self.path).expanduser().parent.mkdir(parents=True, exist_ok=True)
        self._db_lock = threading.RLock()
        self.db = sqlite3.connect(self.path, check_same_thread=False)
        self.db.execute("PRAGMA journal_mode=WAL")
        self._schema()
        self._migrate()
        self._locks: dict[str, threading.RLock] = {}
        self._locks_guard = threading.Lock()

    def _schema(self) -> None:
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS case_state (
            session TEXT PRIMARY KEY, payload TEXT NOT NULL, updated_at REAL);
        CREATE TABLE IF NOT EXISTS fact_log (
            session TEXT, fact_key TEXT, value TEXT, status TEXT, source TEXT,
            turn INTEGER, revision INTEGER, superseded_by INTEGER, ts REAL);
        CREATE TABLE IF NOT EXISTS tool_cache (
            key TEXT PRIMARY KEY, tool TEXT, payload TEXT, deps TEXT,
            state_revision INTEGER, expires REAL, created REAL);
        CREATE TABLE IF NOT EXISTS turns (
            session TEXT, turn INTEGER, role TEXT, content TEXT, meta TEXT, ts REAL);
        CREATE TABLE IF NOT EXISTS traces (
            session TEXT, turn INTEGER, payload TEXT, ts REAL);
        CREATE TABLE IF NOT EXISTS session_info (
            session TEXT PRIMARY KEY, today TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS request_backup (
            session TEXT PRIMARY KEY, turn INTEGER, state TEXT, text TEXT,
            force_memo INTEGER, skip_keys TEXT);
        CREATE TABLE IF NOT EXISTS document_drafts (
            session TEXT, kind TEXT, content TEXT, source_hash TEXT,
            PRIMARY KEY (session, kind));
        """)
        self.db.commit()

    @_synchronized
    def _migrate(self) -> None:
        """Additive migrations only: no table is dropped or rewritten.

        ``turns.request_id`` makes a request idempotent; ``tool_cache.session``
        scopes cache entries so one consultation cannot invalidate another.
        """
        turn_cols = {row[1] for row in self.db.execute("PRAGMA table_info(turns)")}
        if "request_id" not in turn_cols:
            self.db.execute("ALTER TABLE turns ADD COLUMN request_id TEXT")
        self.db.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_turns_request "
            "ON turns(session, request_id) WHERE request_id IS NOT NULL")
        cache_cols = {row[1] for row in self.db.execute("PRAGMA table_info(tool_cache)")}
        if "session" not in cache_cols:
            self.db.execute("ALTER TABLE tool_cache ADD COLUMN session TEXT")
        self.db.execute(
            "CREATE INDEX IF NOT EXISTS idx_tool_cache_session ON tool_cache(session)")
        self.db.commit()

    # -------------------------------------------------------------- locks
    @contextmanager
    def session_lock(self, session: str):
        """Serialize turns of one session; different sessions stay parallel."""
        with self._locks_guard:
            lock = self._locks.setdefault(session, threading.RLock())
        with lock:
            yield

    # -------------------------------------------------------------- state
    @_synchronized
    def load(self, session: str, case_type: str = "") -> CaseState:
        if self.use_memory:
            row = self.db.execute(
                "SELECT payload FROM case_state WHERE session=?", (session,)).fetchone()
            if row:
                return CaseState.from_dict(json.loads(row[0]))
        return CaseState(session=session, case_type=case_type)

    @_synchronized
    def save(self, state: CaseState) -> None:
        if not self.use_memory:
            return
        self.db.execute(
            "INSERT OR REPLACE INTO case_state VALUES (?,?,?)",
            (state.session, json.dumps(state.to_dict(), ensure_ascii=False), time.time()))
        self.db.commit()

    @_synchronized
    def log_fact(self, state: CaseState, fact: Fact) -> None:
        if not self.use_memory:
            return
        self.db.execute(
            "INSERT INTO fact_log VALUES (?,?,?,?,?,?,?,?,?)",
            (state.session, fact.key, json.dumps(fact.value, ensure_ascii=False),
             fact.status, fact.source, fact.turn, fact.revision,
             fact.superseded_by, time.time()))
        self.db.commit()

    @_synchronized
    def log_turn(self, session: str, turn: int, role: str, content: str,
                 meta: dict | None = None, request_id: str | None = None) -> None:
        # Only the assistant row carries the idempotency key; the user row
        # shares the turn number and keeps the key in its meta payload.
        self.db.execute(
            "INSERT INTO turns(session,turn,role,content,meta,ts,request_id) "
            "VALUES (?,?,?,?,?,?,?)",
            (session, turn, role, content,
             json.dumps(meta or {}, ensure_ascii=False), time.time(),
             request_id if role == "assistant" else None))
        self.db.commit()

    @_synchronized
    def find_result(self, session: str, request_id: str) -> dict | None:
        """Return the stored TurnResult payload for an already-seen request."""
        if not request_id:
            return None
        row = self.db.execute(
            "SELECT turn FROM turns WHERE session=? AND request_id=? AND role='assistant' "
            "ORDER BY rowid DESC LIMIT 1", (session, request_id)).fetchone()
        if not row:
            return None
        trace = self.db.execute(
            "SELECT payload FROM traces WHERE session=? AND turn=? ORDER BY rowid DESC LIMIT 1",
            (session, row[0])).fetchone()
        return json.loads(trace[0]) if trace else None

    @_synchronized
    def log_trace(self, session: str, turn: int, payload: dict) -> None:
        self.db.execute("INSERT INTO traces VALUES (?,?,?,?)",
                        (session, turn, json.dumps(payload, ensure_ascii=False), time.time()))
        self.db.commit()

    @_synchronized
    def history(self, session: str) -> list[dict]:
        rows = self.db.execute(
            "SELECT turn, role, content, meta FROM turns WHERE session=? ORDER BY rowid",
            (session,)).fetchall()
        return [{"turn": r[0], "role": r[1], "content": r[2], "meta": json.loads(r[3] or "{}")}
                for r in rows]

    @_synchronized
    def save_session(self, session: str, today: str) -> None:
        self.db.execute("INSERT OR REPLACE INTO session_info VALUES (?,?)",
                        (session, today))
        self.db.commit()

    @_synchronized
    def session_date(self, session: str, default: str = "2026-11-18") -> str:
        row = self.db.execute("SELECT today FROM session_info WHERE session=?",
                              (session,)).fetchone()
        return row[0] if row else default

    @_synchronized
    def session_exists(self, session: str) -> bool:
        return self.db.execute(
            "SELECT 1 FROM case_state WHERE session=? UNION ALL "
            "SELECT 1 FROM session_info WHERE session=? LIMIT 1",
            (session, session)).fetchone() is not None

    @_synchronized
    def list_sessions(self) -> list[dict]:
        # Legacy consultations already have state/turns/traces, so no data rewrite
        # is needed to make them visible in the history picker.
        rows = self.db.execute("""
            SELECT s.session, s.updated_at,
                (SELECT content FROM turns t WHERE t.session=s.session
                 AND role='user' ORDER BY rowid LIMIT 1)
            FROM case_state s ORDER BY s.updated_at DESC, s.session
        """).fetchall()
        return [{"session": sid, "updated_at": ts,
                 "title": " ".join((opening or "未命名咨询").split())[:40],
                 "today": self.session_date(sid)} for sid, ts, opening in rows]

    @_synchronized
    def last_result(self, session: str) -> dict | None:
        row = self.db.execute(
            "SELECT payload FROM traces WHERE session=? ORDER BY rowid DESC LIMIT 1",
            (session,)).fetchone()
        return json.loads(row[0]) if row else None

    @_synchronized
    def result_history(self, session: str, limit: int = 8) -> list[dict]:
        """Stored turn payloads, newest first, for before/after comparison."""
        rows = self.db.execute(
            "SELECT payload FROM traces WHERE session=? ORDER BY rowid DESC LIMIT ?",
            (session, max(1, int(limit)))).fetchall()
        return [json.loads(row[0]) for row in rows]

    @_synchronized
    def next_turn(self, session: str) -> int:
        row = self.db.execute("SELECT MAX(turn) FROM turns WHERE session=?",
                              (session,)).fetchone()
        return (row[0] or 0) + 1

    @_synchronized
    def recent_history(self, session: str, limit: int = 8,
                       max_chars: int = 10000) -> list[dict]:
        """A bounded chronological prompt window; the full log stays on disk."""
        rows = self.db.execute(
            "SELECT role, content FROM turns WHERE session=? "
            "ORDER BY rowid DESC LIMIT ?", (session, max(0, limit))).fetchall()
        selected = []
        remaining = max(0, max_chars)
        for role, content in rows:
            if remaining <= 0:
                break
            if role not in ("user", "assistant"):
                continue
            content = content[:min(3000, remaining)]
            selected.append({"role": role, "content": content})
            remaining -= len(content)
        return list(reversed(selected))

    @_synchronized
    def prepare_request(self, session: str, text: str, force_memo: bool = False,
                        skip_keys: list[str] | None = None) -> None:
        row = self.db.execute("SELECT payload FROM case_state WHERE session=?", (session,)).fetchone()
        self.db.execute("INSERT OR REPLACE INTO request_backup VALUES (?,?,?,?,?,?)",
                        (session, self.next_turn(session), row[0] if row else None,
                         text, int(force_memo), json.dumps(skip_keys or [])))
        self.db.commit()

    @_synchronized
    def rewind_request(self, session: str) -> dict:
        """Undo only the latest request before retrying, avoiding duplicate turns."""
        row = self.db.execute("SELECT turn,state,text,force_memo,skip_keys FROM request_backup WHERE session=?",
                              (session,)).fetchone()
        if row is None or self.next_turn(session) - 1 > row[0]:
            raise ValueError("只能重试最近一条消息。")
        turn, state_json, text, forced, skip_json = row
        current = self.load(session)
        before = CaseState.from_dict(json.loads(state_json)) if state_json else CaseState(session)
        changed = [key for key in set(current.facts) | set(before.facts)
                   if current.value(key) != before.value(key)]
        # Cached analyses depending on facts changed by the failed attempt must
        # not survive a rewind. Public immutable article lookups remain valid.
        self.invalidate(changed, before)
        with self.db:
            for table in ("turns", "traces", "fact_log"):
                self.db.execute(f"DELETE FROM {table} WHERE session=? AND turn>=?", (session, turn))
            if state_json:
                self.db.execute("INSERT OR REPLACE INTO case_state VALUES (?,?,?)",
                                (session, state_json, before.updated_at))
            else:
                self.db.execute("DELETE FROM case_state WHERE session=?", (session,))
        return {"text": text, "force_memo": bool(forced), "skip_keys": json.loads(skip_json)}

    @_synchronized
    def draft(self, session: str, kind: str) -> dict | None:
        row = self.db.execute("SELECT content,source_hash FROM document_drafts WHERE session=? AND kind=?",
                              (session, kind)).fetchone()
        return {"content": row[0], "source_hash": row[1]} if row else None

    @_synchronized
    def save_draft(self, session: str, kind: str, content: str, source_hash: str) -> None:
        self.db.execute("INSERT OR REPLACE INTO document_drafts VALUES (?,?,?,?)",
                        (session, kind, content, source_hash))
        self.db.commit()

    # -------------------------------------------------------------- cache
    @staticmethod
    def cache_key(tool: str, args: dict, deps: list[str], state: CaseState) -> str:
        # Session is part of the key: two consultations never read each
        # other's derived results even when the arguments coincide.
        dep_values = {k: state.value(k) for k in sorted(deps)}
        raw = json.dumps([state.session, corpus_version(), tool, args, dep_values],
                         sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(raw.encode()).hexdigest()

    @_synchronized
    def cache_get(self, key: str, state: CaseState) -> dict | None:
        if not self.use_cache:
            return None
        row = self.db.execute(
            "SELECT payload, expires, deps, state_revision, session FROM tool_cache WHERE key=?",
            (key,)).fetchone()
        if not row:
            return None
        payload, expires, deps, rev, session = row
        if session is not None and session != state.session:
            return None
        if expires < time.time():
            self.db.execute("DELETE FROM tool_cache WHERE key=?", (key,))
            self.db.commit()
            return None
        # A cache entry is only valid if none of its fact dependencies changed.
        for dep in json.loads(deps or "[]"):
            fact = state.facts.get(dep)
            if fact is not None and fact.revision > rev:
                return None
        return json.loads(payload)

    @_synchronized
    def cache_set(self, key: str, tool: str, payload: dict, deps: list[str],
                  state: CaseState, ttl: int = 3600) -> None:
        if not self.use_cache:
            return
        self.db.execute(
            "INSERT OR REPLACE INTO tool_cache"
            "(key,tool,payload,deps,state_revision,expires,created,session) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (key, tool, json.dumps(payload, ensure_ascii=False), json.dumps(deps),
             state.revision, time.time() + ttl, time.time(), state.session))
        self.db.commit()

    @_synchronized
    def invalidate(self, changed_keys: list[str], state: CaseState) -> int:
        """Delete *this session's* cache rows that depend on a changed fact."""
        if not changed_keys:
            return 0
        rows = self.db.execute(
            "SELECT key, deps FROM tool_cache WHERE session=? OR session IS NULL",
            (state.session,)).fetchall()
        removed = 0
        for key, deps in rows:
            if set(json.loads(deps or "[]")) & set(changed_keys):
                self.db.execute("DELETE FROM tool_cache WHERE key=?", (key,))
                removed += 1
        self.db.commit()
        return removed

    @_synchronized
    def cache_stats(self) -> dict:
        row = self.db.execute("SELECT COUNT(*) FROM tool_cache").fetchone()
        return {"entries": row[0] if row else 0}

    @_synchronized
    def close(self) -> None:
        self.db.close()
