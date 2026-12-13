"""SQLite storage layer (FR-01, FR-09, section 6.3)."""
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS profile (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    name TEXT, email TEXT, headline TEXT, experience TEXT, education TEXT,
    portfolio TEXT, links TEXT, updated_at TEXT, cv_text TEXT, cv_filename TEXT
);
CREATE TABLE IF NOT EXISTS skills (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    proficiency TEXT DEFAULT 'intermediate'
);
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT, description TEXT NOT NULL, source_url TEXT, budget TEXT,
    analysis TEXT, match TEXT, risk TEXT, questions TEXT, created_at TEXT
);
CREATE TABLE IF NOT EXISTS proposals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    content TEXT NOT NULL, created_at TEXT
);
CREATE TABLE IF NOT EXISTS reviews (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    proposal_id INTEGER NOT NULL REFERENCES proposals(id) ON DELETE CASCADE,
    score INTEGER, feedback TEXT, created_at TEXT
);
CREATE TABLE IF NOT EXISTS applications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER NOT NULL UNIQUE REFERENCES jobs(id) ON DELETE CASCADE,
    status TEXT NOT NULL DEFAULT 'saved', updated_at TEXT
);
"""

STATUSES = ["saved", "applied", "interview", "won", "rejected", "ignored"]


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def conn():
    c = sqlite3.connect(config.DB_PATH)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys = ON")
    try:
        yield c
        c.commit()
    finally:
        c.close()


def init_db() -> None:
    with conn() as c:
        c.executescript(SCHEMA)
        # lightweight migration for databases created before CV upload existed
        cols = {r["name"] for r in c.execute("PRAGMA table_info(profile)")}
        for col in ("cv_text", "cv_filename"):
            if col not in cols:
                c.execute(f"ALTER TABLE profile ADD COLUMN {col} TEXT")


def dumps(v) -> str:
    return json.dumps(v, ensure_ascii=False)


def loads(v):
    return json.loads(v) if v else None


# ---- profile ----
def save_profile(p: dict) -> None:
    with conn() as c:
        c.execute(
            """INSERT INTO profile (id,name,email,headline,experience,education,portfolio,links,updated_at,
                                   cv_text,cv_filename)
               VALUES (1,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(id) DO UPDATE SET name=excluded.name,email=excluded.email,
               headline=excluded.headline,experience=excluded.experience,education=excluded.education,
               portfolio=excluded.portfolio,links=excluded.links,updated_at=excluded.updated_at,
               cv_text=excluded.cv_text,cv_filename=excluded.cv_filename""",
            (p["name"], p.get("email"), p.get("headline"), p.get("experience"), p.get("education"),
             p.get("portfolio"), dumps(p.get("links", [])), now(), p.get("cv_text"), p.get("cv_filename")),
        )
        c.execute("DELETE FROM skills")
        for s in p.get("skills", []):
            c.execute("INSERT OR IGNORE INTO skills (name, proficiency) VALUES (?,?)",
                      (s["name"].strip(), s.get("proficiency", "intermediate")))


def get_profile() -> dict | None:
    with conn() as c:
        row = c.execute("SELECT * FROM profile WHERE id=1").fetchone()
        if not row:
            return None
        skills = [dict(r) for r in c.execute("SELECT name, proficiency FROM skills ORDER BY name")]
    d = dict(row)
    d["links"] = loads(d.get("links")) or []
    d["skills"] = skills
    return d


# ---- jobs / proposals / history ----
def save_job(job: dict) -> int:
    with conn() as c:
        cur = c.execute(
            """INSERT INTO jobs (title, description, source_url, budget, analysis, match, risk, questions, created_at)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (job.get("title"), job["description"], job.get("source_url"), job.get("budget"),
             dumps(job.get("analysis")), dumps(job.get("match")), dumps(job.get("risk")),
             dumps(job.get("questions")), now()),
        )
        jid = cur.lastrowid
        c.execute("INSERT INTO applications (job_id, status, updated_at) VALUES (?,?,?)",
                  (jid, "saved", now()))
        return jid


def get_job(job_id: int) -> dict | None:
    with conn() as c:
        row = c.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
        if not row:
            return None
        status = c.execute("SELECT status FROM applications WHERE job_id=?", (job_id,)).fetchone()
        props = [dict(r) for r in c.execute("SELECT * FROM proposals WHERE job_id=? ORDER BY id DESC", (job_id,))]
        for p in props:
            rv = c.execute("SELECT score, feedback FROM reviews WHERE proposal_id=? ORDER BY id DESC LIMIT 1",
                           (p["id"],)).fetchone()
            p["review"] = {"score": rv["score"], **(loads(rv["feedback"]) or {})} if rv else None
    d = dict(row)
    for k in ("analysis", "match", "risk", "questions"):
        d[k] = loads(d[k])
    d["status"] = status["status"] if status else "saved"
    d["proposals"] = props
    return d


def list_history() -> list[dict]:
    with conn() as c:
        rows = c.execute(
            """SELECT j.id, j.title, j.budget, j.created_at, j.match, j.risk, a.status,
                      (SELECT COUNT(*) FROM proposals p WHERE p.job_id=j.id) AS proposal_count
               FROM jobs j LEFT JOIN applications a ON a.job_id=j.id ORDER BY j.id DESC"""
        ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        m, k = loads(d.pop("match")) or {}, loads(d.pop("risk")) or {}
        d["compatibility_score"] = m.get("score")
        d["risk_level"] = k.get("level")
        out.append(d)
    return out


def delete_job(job_id: int) -> bool:
    with conn() as c:
        return c.execute("DELETE FROM jobs WHERE id=?", (job_id,)).rowcount > 0


def set_status(job_id: int, status: str) -> bool:
    with conn() as c:
        return c.execute("UPDATE applications SET status=?, updated_at=? WHERE job_id=?",
                         (status, now(), job_id)).rowcount > 0


def save_proposal(job_id: int, content: str) -> int:
    with conn() as c:
        return c.execute("INSERT INTO proposals (job_id, content, created_at) VALUES (?,?,?)",
                         (job_id, content, now())).lastrowid


def save_review(proposal_id: int, review: dict) -> None:
    with conn() as c:
        c.execute("INSERT INTO reviews (proposal_id, score, feedback, created_at) VALUES (?,?,?,?)",
                  (proposal_id, review["overall_score"], dumps(review), now()))
