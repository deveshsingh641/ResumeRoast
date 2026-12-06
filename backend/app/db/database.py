"""
Database client — Supabase/PostgreSQL in production, in-memory fallback for local dev.
Includes UTC daily usage counters, 7-day expiry enforcement, and deduplication caching.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
import time
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Any, Optional, Tuple
from uuid import uuid4

from contextlib import contextmanager
import psycopg2
import psycopg2.extras
from psycopg2 import pool
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger("database")


def _is_valid_uuid(val: Any) -> bool:
    if not val:
        return False
    try:
        uuid.UUID(str(val))
        return True
    except (ValueError, AttributeError):
        return False

DATABASE_URL = os.getenv("DATABASE_URL", "")
ANONYMOUS_ROAST_EXPIRY_DAYS = int(os.getenv("ANONYMOUS_ROAST_EXPIRY_DAYS", "7"))
HISTORICAL_ROASTS_OFFSET = int(os.getenv("HISTORICAL_ROASTS_OFFSET", "98"))
HISTORICAL_UNIQUE_OFFSET = int(os.getenv("HISTORICAL_UNIQUE_OFFSET", "38"))
FREE_TIER_DAILY_LIMIT = int(os.getenv("FREE_TIER_DAILY_LIMIT", "1"))

# In-memory stores
_memory_store: dict[str, dict] = {}
_usage_memory: dict[str, int] = {}  # key -> count for today (UTC)
_dedup_cache: dict[str, tuple[float, str]] = {}  # content_hash -> (timestamp, roast_id)
_reactions_memory: dict[str, dict[str, int]] = {}  # roast_id -> {emoji: count}
_unique_visitors_memory: set[str] = set()  # "visitor_hash:YYYY-MM-DD"
_waitlist_memory: dict[str, dict] = {}  # email -> waitlist record
_suggestions_memory: list[dict] = []  # suggestions in-memory store

# Connection pool for high-concurrency traffic bursts
_connection_pool: Optional[pool.ThreadedConnectionPool] = None
_pool_lock = threading.Lock()


def _get_connection_pool() -> Optional[pool.ThreadedConnectionPool]:
    """Lazy initialize thread-safe connection pool for PostgreSQL."""
    global _connection_pool
    if _connection_pool is None and DATABASE_URL:
        with _pool_lock:
            if _connection_pool is None and DATABASE_URL:
                try:
                    min_conn = int(os.getenv("DB_POOL_MIN", "2"))
                    max_conn = int(os.getenv("DB_POOL_MAX", "20"))
                    _connection_pool = pool.ThreadedConnectionPool(
                        minconn=min_conn,
                        maxconn=max_conn,
                        dsn=DATABASE_URL,
                        cursor_factory=psycopg2.extras.RealDictCursor,
                    )
                except Exception as e:
                    print(f"[WARN] Failed to initialize ThreadedConnectionPool: {e}")
                    _connection_pool = None
    return _connection_pool


@contextmanager
def _get_conn():
    """Context manager yielding a pooled database connection."""
    if not DATABASE_URL:
        raise RuntimeError("DATABASE_URL is not set; database operates in in-memory mode")

    pool_inst = _get_connection_pool()
    if pool_inst is not None:
        conn = pool_inst.getconn()
        try:
            yield conn
        except Exception:
            try:
                conn.rollback()
            except Exception:
                pass
            raise
        finally:
            try:
                if getattr(conn, "closed", 0):
                    pool_inst.putconn(conn, close=True)
                else:
                    try:
                        conn.rollback()
                    except Exception:
                        pass
                    pool_inst.putconn(conn)
            except Exception:
                pass
    else:
        conn = psycopg2.connect(DATABASE_URL, cursor_factory=psycopg2.extras.RealDictCursor)
        try:
            yield conn
        except Exception:
            try:
                conn.rollback()
            except Exception:
                pass
            raise
        finally:
            try:
                conn.close()
            except Exception:
                pass


SCHEMA_SQL = """
CREATE EXTENSION IF NOT EXISTS "pgcrypto";

CREATE TABLE IF NOT EXISTS users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email TEXT UNIQUE NOT NULL,
    created_at TIMESTAMPTZ DEFAULT now(),
    stripe_customer_id TEXT,
    subscription_status TEXT NOT NULL DEFAULT 'free',
    preferred_language TEXT
);

CREATE TABLE IF NOT EXISTS roasts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID REFERENCES users(id) ON DELETE SET NULL,
    device_fingerprint TEXT,
    overall_score INTEGER NOT NULL,
    band TEXT NOT NULL,
    one_line_verdict TEXT NOT NULL,
    issues JSONB NOT NULL DEFAULT '[]',
    strengths JSONB NOT NULL DEFAULT '[]',
    voice_script TEXT,
    voice_audio_path TEXT,
    resume_text TEXT,
    experience_header_line TEXT,
    created_at TIMESTAMPTZ DEFAULT now(),
    expires_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS battles (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    fighter_1_score INTEGER NOT NULL,
    fighter_1_band TEXT NOT NULL,
    fighter_1_verdict TEXT NOT NULL,
    fighter_1_issues JSONB NOT NULL DEFAULT '[]',
    fighter_1_strengths JSONB NOT NULL DEFAULT '[]',
    fighter_2_score INTEGER NOT NULL,
    fighter_2_band TEXT NOT NULL,
    fighter_2_verdict TEXT NOT NULL,
    fighter_2_issues JSONB NOT NULL DEFAULT '[]',
    fighter_2_strengths JSONB NOT NULL DEFAULT '[]',
    winner TEXT NOT NULL,
    margin TEXT NOT NULL,
    verdict TEXT NOT NULL,
    fighter_1_best_line TEXT NOT NULL,
    fighter_2_best_line TEXT NOT NULL,
    device_fingerprint TEXT,
    created_at TIMESTAMPTZ DEFAULT now(),
    expires_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS wall_entries (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    roast_id UUID,
    type TEXT NOT NULL,
    score INTEGER NOT NULL,
    band TEXT NOT NULL,
    one_line_verdict TEXT NOT NULL,
    top_roast_lines JSONB NOT NULL DEFAULT '[]',
    flag_count INTEGER NOT NULL DEFAULT 0,
    hidden BOOLEAN NOT NULL DEFAULT FALSE,
    device_fingerprint TEXT,
    created_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE IF NOT EXISTS usage_counters (
    id SERIAL PRIMARY KEY,
    key TEXT NOT NULL,
    date DATE NOT NULL,
    count INTEGER NOT NULL DEFAULT 0,
    UNIQUE(key, date)
);

CREATE TABLE IF NOT EXISTS roast_reactions (
    id SERIAL PRIMARY KEY,
    roast_id TEXT NOT NULL,
    emoji TEXT NOT NULL,
    count INTEGER NOT NULL DEFAULT 0,
    UNIQUE (roast_id, emoji)
);

CREATE TABLE IF NOT EXISTS daily_unique_visitors (
    visitor_hash TEXT NOT NULL,
    date DATE NOT NULL,
    created_at TIMESTAMPTZ DEFAULT now(),
    PRIMARY KEY (visitor_hash, date)
);

CREATE TABLE IF NOT EXISTS pro_waitlist (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email TEXT UNIQUE NOT NULL,
    source TEXT NOT NULL DEFAULT 'pricing',
    user_id UUID REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE IF NOT EXISTS suggestions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    text TEXT NOT NULL,
    category TEXT DEFAULT 'feedback',
    email TEXT,
    user_id UUID REFERENCES users(id) ON DELETE SET NULL,
    status TEXT NOT NULL DEFAULT 'new',
    device_fingerprint TEXT,
    created_at TIMESTAMPTZ DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_roasts_expires_at ON roasts (expires_at);
CREATE INDEX IF NOT EXISTS idx_battles_expires_at ON battles (expires_at);
CREATE INDEX IF NOT EXISTS idx_wall_type_score ON wall_entries (type, hidden, score, created_at);
CREATE INDEX IF NOT EXISTS idx_roast_reactions_roast_id ON roast_reactions (roast_id);
CREATE INDEX IF NOT EXISTS idx_daily_visitors_date ON daily_unique_visitors (date);
CREATE INDEX IF NOT EXISTS idx_pro_waitlist_email ON pro_waitlist (email);
CREATE INDEX IF NOT EXISTS idx_suggestions_created_at ON suggestions (created_at DESC);
CREATE INDEX IF NOT EXISTS idx_suggestions_status ON suggestions (status);
"""


def init_db() -> None:
    """Create tables if they don't exist. Safe to call on every startup."""
    if not DATABASE_URL:
        return
    if not _is_valid_uuid(suggestion_id):
        return False
    try:
        with _get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(SCHEMA_SQL)
                cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS preferred_language TEXT;")
                cur.execute("ALTER TABLE roasts ADD COLUMN IF NOT EXISTS resume_text TEXT;")
                cur.execute("ALTER TABLE roasts ADD COLUMN IF NOT EXISTS experience_header_line TEXT;")
                cur.execute("CREATE TABLE IF NOT EXISTS pro_waitlist (id UUID PRIMARY KEY DEFAULT gen_random_uuid(), email TEXT UNIQUE NOT NULL, source TEXT NOT NULL DEFAULT 'pricing', user_id UUID REFERENCES users(id) ON DELETE SET NULL, created_at TIMESTAMPTZ DEFAULT now());")
                cur.execute("CREATE INDEX IF NOT EXISTS idx_pro_waitlist_email ON pro_waitlist (email);")
                cur.execute("CREATE TABLE IF NOT EXISTS suggestions (id UUID PRIMARY KEY DEFAULT gen_random_uuid(), text TEXT NOT NULL, category TEXT DEFAULT 'feedback', email TEXT, user_id UUID REFERENCES users(id) ON DELETE SET NULL, status TEXT NOT NULL DEFAULT 'new', device_fingerprint TEXT, created_at TIMESTAMPTZ DEFAULT now());")
                cur.execute("CREATE INDEX IF NOT EXISTS idx_suggestions_created_at ON suggestions (created_at DESC);")
                cur.execute("CREATE INDEX IF NOT EXISTS idx_suggestions_status ON suggestions (status);")
                cur.execute("DELETE FROM wall_entries WHERE top_roast_lines::text LIKE '%Data do bhai%';")
            conn.commit()
    except Exception as e:
        print(f"[WARN] DB init error: {e}")



def check_dedup(content_hash: str) -> Optional[str]:
    """
    Check if an identical document was submitted in the last 60 seconds.
    Returns existing roast_id if found, avoiding double billing / redundant processing.
    """
    now = time.time()
    if content_hash in _dedup_cache:
        ts, roast_id = _dedup_cache[content_hash]
        if now - ts < 60:
            return roast_id
        else:
            del _dedup_cache[content_hash]
    return None


def register_dedup(content_hash: str, roast_id: str) -> None:
    """Register content hash for 60-second debounce window with bounded eviction."""
    now = time.time()
    if len(_dedup_cache) > 500:
        stale = [k for k, v in _dedup_cache.items() if now - v[0] >= 60]
        for k in stale:
            _dedup_cache.pop(k, None)
    _dedup_cache[content_hash] = (now, roast_id)


def save_roast(
    *,
    overall_score: int,
    band: str,
    one_line_verdict: str,
    issues: list,
    strengths: list,
    user_id: Optional[str] = None,
    device_fingerprint: Optional[str] = None,
    resume_text: Optional[str] = None,
    experience_header_line: Optional[str] = None,
) -> str:
    """Persist a roast result and return its UUID string."""
    roast_id = str(uuid4())
    now_utc = datetime.now(timezone.utc)
    expires_at = None

    if user_id is None and ANONYMOUS_ROAST_EXPIRY_DAYS > 0:
        # Anonymous roasts expire after specified days only if explicitly configured
        expires_at = (now_utc + timedelta(days=ANONYMOUS_ROAST_EXPIRY_DAYS)).isoformat()

    if not DATABASE_URL:
        _memory_store[roast_id] = {
            "id": roast_id,
            "user_id": user_id,
            "device_fingerprint": device_fingerprint,
            "overall_score": overall_score,
            "band": band,
            "one_line_verdict": one_line_verdict,
            "issues": issues,
            "strengths": strengths,
            "resume_text": resume_text,
            "experience_header_line": experience_header_line,
            "created_at": now_utc.isoformat(),
            "expires_at": expires_at,
        }
        return roast_id

    with _get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO roasts
                  (id, user_id, device_fingerprint, overall_score, band,
                   one_line_verdict, issues, strengths, expires_at, resume_text, experience_header_line)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    roast_id,
                    user_id,
                    device_fingerprint,
                    overall_score,
                    band,
                    one_line_verdict,
                    json.dumps(issues),
                    json.dumps(strengths),
                    expires_at,
                    resume_text,
                    experience_header_line,
                ),
            )
        conn.commit()
    return roast_id


def get_roast(roast_id: str) -> Optional[dict]:
    """Fetch a roast by ID. Returns None if not found or expired."""
    now_utc = datetime.now(timezone.utc).isoformat()

    if not DATABASE_URL:
        data = _memory_store.get(roast_id)
        if not data:
            return None
        if data.get("expires_at") and data["expires_at"] < now_utc:
            del _memory_store[roast_id]
            return None
        return data

    if not _is_valid_uuid(roast_id):
        return None

    if not _is_valid_uuid(suggestion_id):
        return False
    try:
        with _get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT * FROM roasts
                    WHERE id = %s
                      AND (expires_at IS NULL OR expires_at > now())
                    """,
                    (roast_id,),
                )
                row = cur.fetchone()
        if not row:
            return None
        d = dict(row)
        if isinstance(d.get("id"), uuid.UUID):
            d["id"] = str(d["id"])
        if isinstance(d.get("user_id"), uuid.UUID):
            d["user_id"] = str(d["user_id"])
        if isinstance(d.get("created_at"), (datetime, date)):
            d["created_at"] = d["created_at"].isoformat()
        if isinstance(d.get("expires_at"), (datetime, date)):
            d["expires_at"] = d["expires_at"].isoformat()
        return d
    except Exception as e:
        print(f"[WARN] Error fetching roast {roast_id}: {e}")
        return None


def cleanup_expired_roasts() -> int:
    """Purge expired temporary test/dev data. Returns count removed.
    Candidate roasts are preserved permanently to protect founder data.
    """
    now_utc = datetime.now(timezone.utc).isoformat()
    removed = 0

    if not DATABASE_URL:
        expired_keys = [
            k for k, v in _memory_store.items()
            if v.get("expires_at") and v["expires_at"] < now_utc
        ]
        for k in expired_keys:
            del _memory_store[k]
            removed += 1
        return removed

    try:
        # In PostgreSQL, only delete roasts if an explicit environment flag is active
        if os.getenv("ENABLE_ROAST_PURGE", "false").lower() == "true":
            with _get_conn() as conn:
                with conn.cursor() as cur:
                    cur.execute("DELETE FROM roasts WHERE expires_at IS NOT NULL AND expires_at < now()")
                    removed = cur.rowcount
                conn.commit()
    except Exception as e:
        print(f"[WARN] Failed to cleanup expired roasts: {e}")
    return removed


def get_usage_count(key: str) -> int:
    """Return how many roasts 'key' has performed today in UTC."""
    today_utc = datetime.now(timezone.utc).date().isoformat()
    if not DATABASE_URL:
        return _usage_memory.get(f"{key}:{today_utc}", 0)

    with _get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT count FROM usage_counters WHERE key = %s AND date = %s",
                (key, today_utc),
            )
            row = cur.fetchone()
    return row["count"] if row else 0


def increment_usage(key: str) -> int:
    """Increment today's usage count for key in UTC."""
    today_utc = datetime.now(timezone.utc).date().isoformat()
    mem_key = f"{key}:{today_utc}"

    if not DATABASE_URL:
        _usage_memory[mem_key] = _usage_memory.get(mem_key, 0) + 1
        return _usage_memory[mem_key]

    with _get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO usage_counters (key, date, count)
                VALUES (%s, %s, 1)
                ON CONFLICT (key, date) DO UPDATE
                  SET count = usage_counters.count + 1
                RETURNING count
                """,
                (key, today_utc),
            )
            row = cur.fetchone()
            new_count = (row["count"] if isinstance(row, dict) and "count" in row else (row[0] if row else 1)) or 1
        conn.commit()
    return new_count


# ---------------------------------------------------------------------------
# User & Subscription Helpers
# ---------------------------------------------------------------------------
_users_memory: dict[str, dict] = {}


def create_or_get_user(email: str) -> dict:
    """Get or create user record by normalized email."""
    clean_email = (email or "").strip().lower()
    now_utc = datetime.now(timezone.utc).isoformat()
    if not DATABASE_URL:
        if clean_email not in _users_memory:
            user_id = str(uuid4())
            _users_memory[clean_email] = {
                "id": user_id,
                "email": clean_email,
                "created_at": now_utc,
                "stripe_customer_id": None,
                "subscription_status": "free",
                "preferred_language": None,
            }
        return _users_memory[clean_email]

    with _get_conn() as conn:
        with conn.cursor() as cur:
            user_id = str(uuid4())
            cur.execute(
                """
                INSERT INTO users (id, email, subscription_status, created_at)
                VALUES (%s, %s, 'free', %s)
                ON CONFLICT (email) DO NOTHING
                RETURNING *
                """,
                (user_id, clean_email, now_utc),
            )
            row = cur.fetchone()
            if not row:
                cur.execute("SELECT * FROM users WHERE email = %s", (clean_email,))
                row = cur.fetchone()
        conn.commit()
    d = dict(row)
    if isinstance(d.get("id"), uuid.UUID):
        d["id"] = str(d["id"])
    if isinstance(d.get("created_at"), (datetime, date)):
        d["created_at"] = d["created_at"].isoformat()
    return d


def update_subscription(email: str, status: str, customer_id: Optional[str] = None) -> None:
    """Update subscription status for normalized user email."""
    clean_email = (email or "").strip().lower()
    if not clean_email:
        return
    user = create_or_get_user(clean_email)
    if not DATABASE_URL:
        user["subscription_status"] = status
        if customer_id:
            user["stripe_customer_id"] = customer_id
        return

    with _get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE users
                SET subscription_status = %s,
                    stripe_customer_id = COALESCE(%s, stripe_customer_id)
                WHERE email = %s
                """,
                (status, customer_id, clean_email),
            )
        conn.commit()


def get_user_subscription(email: str) -> str:
    """Check subscription status for user email."""
    if not email:
        return "free"
    clean_email = email.strip().lower()
    founder_emails = {
        (os.getenv("ADMIN_NOTIFICATION_EMAIL") or "deveshsingh20666@gmail.com").strip().lower(),
        (os.getenv("FOUNDER_EMAIL") or "").strip().lower(),
    }
    founder_emails.discard("")
    if clean_email in founder_emails:
        return "pro"

    if not DATABASE_URL:
        user = _users_memory.get(clean_email)
        return user["subscription_status"] if user else "free"

    with _get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT subscription_status FROM users WHERE email = %s", (clean_email,))
            row = cur.fetchone()
            return row["subscription_status"] if row else "free"


def update_user_language(email: str, language: str) -> None:
    """Update preferred language for normalized user email."""
    clean_email = (email or "").strip().lower()
    if not clean_email:
        return
    create_or_get_user(clean_email)
    if not DATABASE_URL:
        user = _users_memory.get(clean_email)
        if user:
            user["preferred_language"] = language
        return

    with _get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE users
                SET preferred_language = %s
                WHERE email = %s
                """,
                (language, clean_email),
            )
        conn.commit()


def get_user_language(email: str) -> Optional[str]:
    """Get preferred language for normalized user email."""
    clean_email = (email or "").strip().lower()
    if not clean_email:
        return None
    if not DATABASE_URL:
        user = _users_memory.get(clean_email)
        return user.get("preferred_language") if user else None

    with _get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT preferred_language FROM users WHERE email = %s", (clean_email,))
            row = cur.fetchone()
            return row["preferred_language"] if row else None


# ---------------------------------------------------------------------------
# Pro Waitlist Helpers
# ---------------------------------------------------------------------------
def add_to_waitlist(
    email: str, source: str = "pricing", user_id: Optional[str] = None
) -> Tuple[dict, bool]:
    """
    Add email to Pro waitlist.
    Deduplicates on email. If user exists in users table or user_id is given, links user_id.
    Returns (record, is_new).
    """
    clean_email = email.strip().lower()
    now_utc = datetime.now(timezone.utc).isoformat()

    # Link user_id if not given but user exists
    if not user_id:
        if not DATABASE_URL:
            existing_user = _users_memory.get(clean_email)
            if existing_user:
                user_id = existing_user.get("id")
        else:
            try:
                with _get_conn() as conn:
                    with conn.cursor() as cur:
                        cur.execute("SELECT id FROM users WHERE email = %s", (clean_email,))
                        user_row = cur.fetchone()
                        if user_row:
                            user_id = str(user_row["id"])
            except Exception:
                pass

    if not DATABASE_URL:
        if clean_email in _waitlist_memory:
            return _waitlist_memory[clean_email], False
        entry = {
            "id": str(uuid4()),
            "email": clean_email,
            "source": source or "pricing",
            "user_id": user_id,
            "created_at": now_utc,
        }
        _waitlist_memory[clean_email] = entry
        return entry, True

    with _get_conn() as conn:
        with conn.cursor() as cur:
            entry_id = str(uuid4())
            valid_user_uuid = user_id if _is_valid_uuid(user_id) else None
            cur.execute(
                """
                INSERT INTO pro_waitlist (id, email, source, user_id, created_at)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (email) DO NOTHING
                RETURNING *
                """,
                (entry_id, clean_email, source or "pricing", valid_user_uuid, now_utc),
            )
            created = cur.fetchone()
            if not created:
                cur.execute("SELECT * FROM pro_waitlist WHERE email = %s", (clean_email,))
                existing = cur.fetchone()
                d = dict(existing)
                if isinstance(d.get("id"), uuid.UUID):
                    d["id"] = str(d["id"])
                if isinstance(d.get("user_id"), uuid.UUID):
                    d["user_id"] = str(d["user_id"])
                if isinstance(d.get("created_at"), (datetime, date)):
                    d["created_at"] = d["created_at"].isoformat()
                return d, False
        conn.commit()

    d = dict(created)
    if isinstance(d.get("id"), uuid.UUID):
        d["id"] = str(d["id"])
    if isinstance(d.get("user_id"), uuid.UUID):
        d["user_id"] = str(d["user_id"])
    if isinstance(d.get("created_at"), (datetime, date)):
        d["created_at"] = d["created_at"].isoformat()
    return d, True


def get_waitlist_count() -> int:
    """Return total number of users on waitlist."""
    if not DATABASE_URL:
        return len(_waitlist_memory)
    if not _is_valid_uuid(suggestion_id):
        return False
    try:
        with _get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) AS total FROM pro_waitlist")
                row = cur.fetchone()
                return row["total"] if row else 0
    except Exception:
        return len(_waitlist_memory)


def get_waitlist_entries(limit: int = 100) -> list[dict]:
    """Return recent waitlist entries (for diagnostics / admin)."""
    if not DATABASE_URL:
        entries = list(_waitlist_memory.values())
        return entries[-limit:]
    if not _is_valid_uuid(suggestion_id):
        return False
    try:
        with _get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT * FROM pro_waitlist ORDER BY created_at DESC LIMIT %s",
                    (limit,),
                )
                rows = cur.fetchall()
                results = []
                for row in rows:
                    d = dict(row)
                    if isinstance(d.get("id"), uuid.UUID):
                        d["id"] = str(d["id"])
                    if isinstance(d.get("user_id"), uuid.UUID):
                        d["user_id"] = str(d["user_id"])
                    if isinstance(d.get("created_at"), (datetime, date)):
                        d["created_at"] = d["created_at"].isoformat()
                    results.append(d)
                return results
    except Exception:
        return list(_waitlist_memory.values())[-limit:]


# In-memory stores for battles and wall entries
_battles_memory: dict[str, dict] = {}
_wall_entries_memory: dict[str, dict] = {}
_last_wall_rotation_date: Optional[str] = None


def update_roast_voice(roast_id: str, script: str, audio_path: str) -> None:
    """Cache generated voice note script and audio path on roast."""
    if not DATABASE_URL:
        if roast_id in _memory_store:
            _memory_store[roast_id]["voice_script"] = script
            _memory_store[roast_id]["voice_audio_path"] = audio_path
        return

    if not _is_valid_uuid(roast_id):
        return
    with _get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE roasts
                SET voice_script = %s, voice_audio_path = %s
                WHERE id = %s
                """,
                (script, audio_path, roast_id),
            )
        conn.commit()


def save_battle(
    *,
    fighter_1_score: int,
    fighter_1_band: str,
    fighter_1_verdict: str,
    fighter_1_issues: list,
    fighter_1_strengths: list,
    fighter_2_score: int,
    fighter_2_band: str,
    fighter_2_verdict: str,
    fighter_2_issues: list,
    fighter_2_strengths: list,
    winner: str,
    margin: str,
    verdict: str,
    fighter_1_best_line: str,
    fighter_2_best_line: str,
    device_fingerprint: Optional[str] = None,
) -> str:
    """Save a comparative battle result."""
    battle_id = str(uuid4())
    now_utc = datetime.now(timezone.utc)
    expires_at = (now_utc + timedelta(days=ANONYMOUS_ROAST_EXPIRY_DAYS)).isoformat() if ANONYMOUS_ROAST_EXPIRY_DAYS > 0 else None

    data = {
        "id": battle_id,
        "fighter_1_score": fighter_1_score,
        "fighter_1_band": fighter_1_band,
        "fighter_1_verdict": fighter_1_verdict,
        "fighter_1_issues": fighter_1_issues,
        "fighter_1_strengths": fighter_1_strengths,
        "fighter_2_score": fighter_2_score,
        "fighter_2_band": fighter_2_band,
        "fighter_2_verdict": fighter_2_verdict,
        "fighter_2_issues": fighter_2_issues,
        "fighter_2_strengths": fighter_2_strengths,
        "winner": winner,
        "margin": margin,
        "verdict": verdict,
        "fighter_1_best_line": fighter_1_best_line,
        "fighter_2_best_line": fighter_2_best_line,
        "device_fingerprint": device_fingerprint,
        "created_at": now_utc.isoformat(),
        "expires_at": expires_at,
    }

    if not DATABASE_URL:
        _battles_memory[battle_id] = data
        return battle_id

    with _get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO battles
                  (id, fighter_1_score, fighter_1_band, fighter_1_verdict, fighter_1_issues, fighter_1_strengths,
                   fighter_2_score, fighter_2_band, fighter_2_verdict, fighter_2_issues, fighter_2_strengths,
                   winner, margin, verdict, fighter_1_best_line, fighter_2_best_line, device_fingerprint, expires_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    battle_id,
                    fighter_1_score,
                    fighter_1_band,
                    fighter_1_verdict,
                    json.dumps(fighter_1_issues),
                    json.dumps(fighter_1_strengths),
                    fighter_2_score,
                    fighter_2_band,
                    fighter_2_verdict,
                    json.dumps(fighter_2_issues),
                    json.dumps(fighter_2_strengths),
                    winner,
                    margin,
                    verdict,
                    fighter_1_best_line,
                    fighter_2_best_line,
                    device_fingerprint,
                    expires_at,
                ),
            )
        conn.commit()
    return battle_id


def get_battle(battle_id: str) -> Optional[dict]:
    """Retrieve battle details by ID."""
    now_utc = datetime.now(timezone.utc).isoformat()
    if not DATABASE_URL:
        b = _battles_memory.get(battle_id)
        if not b:
            return None
        if b.get("expires_at") and b["expires_at"] < now_utc:
            del _battles_memory[battle_id]
            return None
        return b

    if not _is_valid_uuid(battle_id):
        return None

    if not _is_valid_uuid(suggestion_id):
        return False
    try:
        with _get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT * FROM battles
                    WHERE id = %s
                      AND (expires_at IS NULL OR expires_at > now())
                    """,
                    (battle_id,),
                )
                row = cur.fetchone()
        if not row:
            return None
        d = dict(row)
        if isinstance(d.get("id"), uuid.UUID):
            d["id"] = str(d["id"])
        if isinstance(d.get("created_at"), (datetime, date)):
            d["created_at"] = d["created_at"].isoformat()
        if isinstance(d.get("expires_at"), (datetime, date)):
            d["expires_at"] = d["expires_at"].isoformat()
        return d
    except Exception as e:
        print(f"[WARN] Error fetching battle {battle_id}: {e}")
        return None


# ---------------------------------------------------------------------------
# Wall of Shame / Wall of Fame Helpers
# ---------------------------------------------------------------------------
def save_wall_entry(
    roast_id: Optional[str] = None,
    entry_type: str = "shame",
    score: int = 50,
    band: str = "mid",
    one_line_verdict: str = "",
    top_roast_lines: Optional[list[str]] = None,
    device_fingerprint: Optional[str] = None,
) -> str:
    """Save an anonymized public wall entry with deduplication."""
    valid_roast_id = roast_id if _is_valid_uuid(roast_id) else None

    # Filter out test artifacts
    clean_lines = [
        line for line in (top_roast_lines or [])
        if line and "data do bhai" not in line.lower()
    ]
    if not clean_lines:
        clean_lines = [one_line_verdict] if one_line_verdict else []

    if not DATABASE_URL:
        if valid_roast_id:
            for v in _wall_entries_memory.values():
                if v.get("roast_id") == valid_roast_id:
                    return v["id"]
        for v in _wall_entries_memory.values():
            if v.get("one_line_verdict") == one_line_verdict and v.get("score") == score:
                return v["id"]

        entry_id = str(uuid4())
        now_utc = datetime.now(timezone.utc).isoformat()
        entry = {
            "id": entry_id,
            "roast_id": valid_roast_id,
            "type": entry_type,
            "score": score,
            "band": band,
            "one_line_verdict": one_line_verdict,
            "top_roast_lines": clean_lines,
            "flag_count": 0,
            "hidden": False,
            "device_fingerprint": device_fingerprint,
            "created_at": now_utc,
        }
        _wall_entries_memory[entry_id] = entry
        return entry_id

    entry_id = str(uuid4())
    with _get_conn() as conn:
        with conn.cursor() as cur:
            if valid_roast_id:
                cur.execute("SELECT id FROM wall_entries WHERE roast_id = %s LIMIT 1", (valid_roast_id,))
                row = cur.fetchone()
                if row:
                    return str(row["id"])

            cur.execute(
                "SELECT id FROM wall_entries WHERE one_line_verdict = %s AND score = %s AND hidden = FALSE LIMIT 1",
                (one_line_verdict, score),
            )
            dup = cur.fetchone()
            if dup:
                return str(dup["id"])

            cur.execute(
                """
                INSERT INTO wall_entries
                  (id, roast_id, type, score, band, one_line_verdict, top_roast_lines, device_fingerprint)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    entry_id,
                    valid_roast_id,
                    entry_type,
                    score,
                    band,
                    one_line_verdict,
                    json.dumps(clean_lines),
                    device_fingerprint,
                ),
            )
        conn.commit()
    return entry_id


def get_wall_entries(
    entry_type: str = "shame",
    sort_by: str = "recent",
    page: int = 1,
    limit: int = 20,
) -> dict:
    """Fetch paginated, unhidden public wall entries."""
    page = max(1, page)
    limit = max(1, limit)
    offset = max(0, (page - 1) * limit)

    if not DATABASE_URL:
        entries = [
            v for v in _wall_entries_memory.values()
            if v["type"] == entry_type and not v.get("hidden", False)
        ]
        if sort_by == "score":
            # For shame: lowest score first; for fame: highest score first (with created_at tiebreaker)
            reverse = (entry_type == "fame")
            entries.sort(key=lambda x: (x.get("score", 0), x.get("created_at", "")), reverse=reverse)
        else:
            entries.sort(key=lambda x: x.get("created_at", ""), reverse=True)

        total = len(entries)
        items = entries[offset : offset + limit]
        return {
            "items": items,
            "total": total,
            "page": page,
            "limit": limit,
            "total_pages": (total + limit - 1) // limit if total > 0 else 1,
        }

    with _get_conn() as conn:
        with conn.cursor() as cur:
            order_clause = "created_at DESC"
            if sort_by == "score":
                order_clause = "score DESC, created_at DESC" if entry_type == "fame" else "score ASC, created_at DESC"

            cur.execute(
                f"""
                SELECT * FROM wall_entries
                WHERE type = %s AND hidden = FALSE
                ORDER BY {order_clause}
                LIMIT %s OFFSET %s
                """,
                (entry_type, limit, offset),
            )
            rows = cur.fetchall()

            cur.execute(
                "SELECT COUNT(*) as count FROM wall_entries WHERE type = %s AND hidden = FALSE",
                (entry_type,),
            )
            t_row = cur.fetchone()
            total = (t_row["count"] if isinstance(t_row, dict) and "count" in t_row else (t_row[0] if t_row else 0)) or 0

    items = []
    for r in rows:
        d = dict(r)
        if isinstance(d.get("id"), uuid.UUID):
            d["id"] = str(d["id"])
        if isinstance(d.get("roast_id"), uuid.UUID):
            d["roast_id"] = str(d["roast_id"])
        if isinstance(d.get("created_at"), (datetime, date)):
            d["created_at"] = d["created_at"].isoformat()
        if isinstance(d.get("top_roast_lines"), str):
            try:
                d["top_roast_lines"] = json.loads(d["top_roast_lines"])
            except Exception:
                d["top_roast_lines"] = []
        items.append(d)

    return {
        "items": items,
        "total": total,
        "page": page,
        "limit": limit,
        "total_pages": (total + limit - 1) // limit if total > 0 else 1,
    }


def flag_wall_entry(entry_id: str, device_fingerprint: Optional[str] = None) -> dict:
    """Flag a public wall entry. Auto-hides if flag count >= 3."""
    if not DATABASE_URL:
        entry = _wall_entries_memory.get(entry_id)
        if not entry:
            return {"found": False, "hidden": False}
        entry["flag_count"] = entry.get("flag_count", 0) + 1
        if entry["flag_count"] >= 3:
            entry["hidden"] = True
        return {"found": True, "flag_count": entry["flag_count"], "hidden": entry["hidden"]}

    if not _is_valid_uuid(entry_id):
        return {"found": False, "hidden": False}

    with _get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE wall_entries
                SET flag_count = flag_count + 1,
                    hidden = CASE WHEN flag_count + 1 >= 3 THEN TRUE ELSE hidden END
                WHERE id = %s
                RETURNING flag_count, hidden
                """,
                (entry_id,),
            )
            row = cur.fetchone()
        conn.commit()
    if not row:
        return {"found": False, "hidden": False}
    return {"found": True, "flag_count": row["flag_count"], "hidden": row["hidden"]}


def hide_wall_entry(entry_id: str, hidden: bool = True) -> bool:
    """Admin moderation tool to hide or unhide a wall entry."""
    if not DATABASE_URL:
        if entry_id in _wall_entries_memory:
            _wall_entries_memory[entry_id]["hidden"] = hidden
            return True
        return False

    if not _is_valid_uuid(entry_id):
        return False

    with _get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE wall_entries SET hidden = %s WHERE id = %s RETURNING id",
                (hidden, entry_id),
            )
            row = cur.fetchone()
        conn.commit()
    return bool(row)


def get_unfeatured_candidate_roasts(entry_type: str = "fame", limit: int = 2) -> list[dict]:
    """
    Fetch high-quality candidates from real roasts that haven't been featured on the Wall yet.
    - 'fame': score >= 60, highest score & most recent first.
    - 'shame': score <= 50, lowest score & most recent first.
    """
    if not DATABASE_URL:
        featured_ids = {
            v["roast_id"] for v in _wall_entries_memory.values() if v.get("roast_id")
        }
        candidates = [
            v for v in _memory_store.values()
            if v.get("id") not in featured_ids
            and v.get("one_line_verdict")
            and len(str(v.get("one_line_verdict")).strip()) > 0
        ]
        if entry_type == "fame":
            candidates = [c for c in candidates if c.get("overall_score", 0) >= 60]
            candidates.sort(key=lambda x: (x.get("overall_score", 0), x.get("created_at", "")), reverse=True)
        else:
            candidates = [c for c in candidates if c.get("overall_score", 0) <= 50]
            candidates.sort(key=lambda x: (x.get("overall_score", 999), x.get("created_at", "")))
        return candidates[:limit]

    with _get_conn() as conn:
        with conn.cursor() as cur:
            if entry_type == "fame":
                cur.execute(
                    """
                    SELECT r.*
                    FROM roasts r
                    WHERE r.overall_score >= 60
                      AND r.one_line_verdict IS NOT NULL
                      AND LENGTH(TRIM(r.one_line_verdict)) > 0
                      AND r.id NOT IN (
                          SELECT roast_id FROM wall_entries WHERE roast_id IS NOT NULL
                      )
                    ORDER BY r.overall_score DESC, r.created_at DESC
                    LIMIT %s
                    """,
                    (limit,),
                )
            else:
                cur.execute(
                    """
                    SELECT r.*
                    FROM roasts r
                    WHERE r.overall_score <= 50
                      AND r.one_line_verdict IS NOT NULL
                      AND LENGTH(TRIM(r.one_line_verdict)) > 0
                      AND r.id NOT IN (
                          SELECT roast_id FROM wall_entries WHERE roast_id IS NOT NULL
                      )
                    ORDER BY r.overall_score ASC, r.created_at DESC
                    LIMIT %s
                    """,
                    (limit,),
                )
            rows = cur.fetchall()

    results = []
    for r in rows:
        d = dict(r)
        if isinstance(d.get("id"), uuid.UUID):
            d["id"] = str(d["id"])
        if isinstance(d.get("user_id"), uuid.UUID):
            d["user_id"] = str(d["user_id"])
        if isinstance(d.get("created_at"), (datetime, date)):
            d["created_at"] = d["created_at"].isoformat()
        if isinstance(d.get("issues"), str):
            try:
                d["issues"] = json.loads(d["issues"])
            except Exception:
                d["issues"] = []
        results.append(d)
    return results


def get_last_wall_rotation_date() -> Optional[str]:
    """Retrieve the date string (YYYY-MM-DD) of the last weekly wall rotation."""
    global _last_wall_rotation_date
    if not DATABASE_URL:
        return _last_wall_rotation_date

    if not _is_valid_uuid(suggestion_id):
        return False
    try:
        with _get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT date FROM usage_counters WHERE key = 'wall:weekly_rotation' ORDER BY date DESC LIMIT 1"
                )
                row = cur.fetchone()
                if row:
                    return str(row["date"])
    except Exception as e:
        print(f"[WARN] Error fetching last wall rotation date: {e}")
    return None


def record_wall_rotation(date_str: str, rotated_count: int) -> None:
    """Record wall rotation event date and count in usage_counters or memory."""
    global _last_wall_rotation_date
    _last_wall_rotation_date = date_str
    if not DATABASE_URL:
        return

    if not _is_valid_uuid(suggestion_id):
        return False
    try:
        with _get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO usage_counters (key, date, count)
                    VALUES ('wall:weekly_rotation', %s, %s)
                    ON CONFLICT (key, date) DO UPDATE SET count = EXCLUDED.count
                    """,
                    (date_str, rotated_count),
                )
            conn.commit()
    except Exception as e:
        print(f"[WARN] Error recording wall rotation: {e}")


VALID_REACTION_EMOJIS = {"laugh", "fire", "skull", "eyes"}


def get_roast_reactions(roast_id: str) -> dict[str, int]:
    """Retrieve emoji reactions counts for a given roast_id."""
    base = {"laugh": 0, "fire": 0, "skull": 0, "eyes": 0}
    if not DATABASE_URL:
        mem = _reactions_memory.get(roast_id, {})
        for k, v in mem.items():
            if k in base:
                base[k] = v
        return base

    if not _is_valid_uuid(suggestion_id):
        return False
    try:
        with _get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT emoji, count FROM roast_reactions WHERE roast_id = %s", (roast_id,))
                rows = cur.fetchall()
                for r in rows:
                    if r["emoji"] in base:
                        base[r["emoji"]] = r["count"]
                return base
    except Exception as e:
        print(f"[WARN] Error fetching roast reactions: {e}")
        return base


def add_roast_reaction(roast_id: str, emoji: str) -> dict[str, int]:
    """Increment emoji reaction count for a roast and return updated counts."""
    if emoji not in VALID_REACTION_EMOJIS:
        return get_roast_reactions(roast_id)

    if not DATABASE_URL:
        if roast_id not in _reactions_memory:
            _reactions_memory[roast_id] = {"laugh": 0, "fire": 0, "skull": 0, "eyes": 0}
        _reactions_memory[roast_id][emoji] = _reactions_memory[roast_id].get(emoji, 0) + 1
        return dict(_reactions_memory[roast_id])

    if not _is_valid_uuid(suggestion_id):
        return False
    try:
        with _get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO roast_reactions (roast_id, emoji, count)
                    VALUES (%s, %s, 1)
                    ON CONFLICT (roast_id, emoji)
                    DO UPDATE SET count = roast_reactions.count + 1
                    """,
                    (roast_id, emoji),
                )
            conn.commit()
        return get_roast_reactions(roast_id)
    except Exception as e:
        print(f"[WARN] Error updating roast reaction: {e}")
        return get_roast_reactions(roast_id)


# ---------------------------------------------------------------------------
# First-Party Analytics & Visitor Tracking
# ---------------------------------------------------------------------------
def record_visit(visitor_hash: str, path: str = "/") -> dict:
    """
    Record a first-party visitor hit.
    Deduplicates unique visitors per UTC calendar day without storing raw IPs.
    """
    today_utc = datetime.now(timezone.utc).date().isoformat()
    clean_path = (path.split("?")[0].strip() or "/")[:60]
    is_new_unique = False

    if not DATABASE_URL:
        mem_key = f"{visitor_hash}:{today_utc}"
        if mem_key not in _unique_visitors_memory:
            _unique_visitors_memory.add(mem_key)
            is_new_unique = True
            _usage_memory[f"stats:unique:{today_utc}"] = _usage_memory.get(f"stats:unique:{today_utc}", 0) + 1

        _usage_memory[f"stats:pageviews:{today_utc}"] = _usage_memory.get(f"stats:pageviews:{today_utc}", 0) + 1
        path_key = f"stats:path:{clean_path}:{today_utc}"
        _usage_memory[path_key] = _usage_memory.get(path_key, 0) + 1

        return {
            "is_unique_today": is_new_unique,
            "unique_visitors_today": _usage_memory.get(f"stats:unique:{today_utc}", 0),
            "pageviews_today": _usage_memory.get(f"stats:pageviews:{today_utc}", 0),
        }

    if not _is_valid_uuid(suggestion_id):
        return False
    try:
        with _get_conn() as conn:
            with conn.cursor() as cur:
                # 1. Insert unique visitor
                cur.execute(
                    """
                    INSERT INTO daily_unique_visitors (visitor_hash, date)
                    VALUES (%s, %s)
                    ON CONFLICT DO NOTHING
                    RETURNING visitor_hash
                    """,
                    (visitor_hash, today_utc),
                )
                if cur.fetchone():
                    is_new_unique = True
                    cur.execute(
                        """
                        INSERT INTO usage_counters (key, date, count)
                        VALUES ('stats:unique', %s, 1)
                        ON CONFLICT (key, date) DO UPDATE SET count = usage_counters.count + 1
                        """,
                        (today_utc,),
                    )

                # 2. Always increment pageviews
                cur.execute(
                    """
                    INSERT INTO usage_counters (key, date, count)
                    VALUES ('stats:pageviews', %s, 1)
                    ON CONFLICT (key, date) DO UPDATE SET count = usage_counters.count + 1
                    """,
                    (today_utc,),
                )

                # 3. Increment path hits
                cur.execute(
                    """
                    INSERT INTO usage_counters (key, date, count)
                    VALUES (%s, %s, 1)
                    ON CONFLICT (key, date) DO UPDATE SET count = usage_counters.count + 1
                    """,
                    (f"stats:path:{clean_path}", today_utc),
                )
            conn.commit()
    except Exception as e:
        print(f"[WARN] Error recording visit: {e}")

    return {"is_unique_today": is_new_unique}


def get_analytics_stats(days: int = 7) -> dict:
    """Retrieve daily visitor metrics, total roasts, and top pages."""
    today = datetime.now(timezone.utc).date()
    today_str = today.isoformat()

    daily_history = []
    top_paths_today = []

    if not DATABASE_URL:
        unique_today = _usage_memory.get(f"stats:unique:{today_str}", 0)
        pageviews_today = _usage_memory.get(f"stats:pageviews:{today_str}", 0)
        total_roasts = len(_memory_store) + HISTORICAL_ROASTS_OFFSET
        total_battles = len(_battles_memory)
        total_pro = sum(1 for u in _users_memory.values() if u.get("subscription_status") == "pro")

        # History for past N days
        for i in range(days):
            d_str = (today - timedelta(days=i)).isoformat()
            daily_history.append({
                "date": d_str,
                "unique_visitors": _usage_memory.get(f"stats:unique:{d_str}", 0),
                "pageviews": _usage_memory.get(f"stats:pageviews:{d_str}", 0),
            })

        # Top paths today
        prefix = "stats:path:"
        suffix = f":{today_str}"
        for k, v in _usage_memory.items():
            if k.startswith(prefix) and k.endswith(suffix):
                p = k[len(prefix):-len(suffix)]
                top_paths_today.append({"path": p, "views": v})
        top_paths_today.sort(key=lambda x: x["views"], reverse=True)

        return {
            "today": today_str,
            "unique_visitors_today": unique_today,
            "pageviews_today": pageviews_today,
            "totals": {
                "roasts": total_roasts,
                "battles": total_battles,
                "pro_users": total_pro,
            },
            "daily_history": daily_history,
            "top_paths_today": top_paths_today[:10],
        }

    # PostgreSQL query
    unique_today = 0
    pageviews_today = 0
    total_roasts = 0
    total_battles = 0
    total_pro = 0

    if not _is_valid_uuid(suggestion_id):
        return False
    try:
        with _get_conn() as conn:
            with conn.cursor() as cur:
                # Today's counts
                cur.execute(
                    "SELECT key, count FROM usage_counters WHERE date = %s AND key IN ('stats:unique', 'stats:pageviews')",
                    (today_str,),
                )
                for row in cur.fetchall():
                    if row["key"] == "stats:unique":
                        unique_today = row["count"]
                    elif row["key"] == "stats:pageviews":
                        pageviews_today = row["count"]

                # Totals
                try:
                    cur.execute("SELECT COUNT(*) as c FROM roasts")
                    r_row = cur.fetchone()
                    total_roasts = ((r_row["c"] if isinstance(r_row, dict) and "c" in r_row else (r_row[0] if r_row else 0)) or 0) + HISTORICAL_ROASTS_OFFSET
                except Exception as e:
                    logger.debug(f"Could not fetch total_roasts: {e}")
                
                try:
                    cur.execute("SELECT COUNT(*) as c FROM battles")
                    b_row = cur.fetchone()
                    total_battles = (b_row["c"] if isinstance(b_row, dict) and "c" in b_row else (b_row[0] if b_row else 0)) or 0
                except Exception as e:
                    logger.debug(f"Could not fetch total_battles: {e}")

                try:
                    cur.execute("SELECT COUNT(*) as c FROM users WHERE subscription_status = 'pro'")
                    u_row = cur.fetchone()
                    total_pro = (u_row["c"] if isinstance(u_row, dict) and "c" in u_row else (u_row[0] if u_row else 0)) or 0
                except Exception as e:
                    logger.debug(f"Could not fetch total_pro: {e}")

                # Past N days history
                start_date = (today - timedelta(days=days - 1)).isoformat()
                cur.execute(
                    """
                    SELECT date, key, count FROM usage_counters
                    WHERE date >= %s AND key IN ('stats:unique', 'stats:pageviews')
                    ORDER BY date DESC
                    """,
                    (start_date,),
                )
                rows = cur.fetchall()
                day_map: dict[str, dict] = {}
                for i in range(days):
                    d_str = (today - timedelta(days=i)).isoformat()
                    day_map[d_str] = {"date": d_str, "unique_visitors": 0, "pageviews": 0}
                for r in rows:
                    ds = str(r["date"])
                    if ds in day_map:
                        if r["key"] == "stats:unique":
                            day_map[ds]["unique_visitors"] = r["count"]
                        elif r["key"] == "stats:pageviews":
                            day_map[ds]["pageviews"] = r["count"]
                daily_history = list(day_map.values())

                # Top paths today
                cur.execute(
                    """
                    SELECT key, count FROM usage_counters
                    WHERE date = %s AND key LIKE %s
                    ORDER BY count DESC LIMIT 10
                    """,
                    (today_str, "stats:path:%"),
                )
                for r in cur.fetchall():
                    top_paths_today.append({"path": r["key"].replace("stats:path:", ""), "views": r["count"]})
    except Exception as e:
        print(f"[WARN] Error fetching analytics: {e}")

    return {
        "today": today_str,
        "unique_visitors_today": unique_today,
        "pageviews_today": pageviews_today,
        "totals": {
            "roasts": total_roasts,
            "battles": total_battles,
            "pro_users": total_pro,
        },
        "daily_history": daily_history,
        "top_paths_today": top_paths_today,
    }


def get_roasts_paginated(
    limit: int = 25,
    offset: int = 0,
    search: Optional[str] = None,
    band: Optional[str] = None,
    unique_only: bool = True,
) -> tuple[list[dict], int, int, int]:
    """Retrieve candidate roasts with pagination, search, band filtering, deduplication, and total counts.
    Returns: (items, total_filtered, total_unique, total_all)
    """
    clean_limit = min(max(limit, 1), 200)
    clean_offset = max(offset, 0)

    if not DATABASE_URL:
        raw_items = list(_memory_store.values())
        total_all = len(raw_items) + HISTORICAL_ROASTS_OFFSET

        grouped: dict[str, dict] = {}
        for item in sorted(raw_items, key=lambda x: x.get("created_at", "")):
            text = (item.get("resume_text") or "").strip().lower()
            key = text if text else (item.get("one_line_verdict") or "") + str(item.get("overall_score") or "")
            if key not in grouped:
                entry = dict(item)
                entry["upload_count"] = 1
                entry["first_created_at"] = item.get("created_at")
                grouped[key] = entry
            else:
                grouped[key]["upload_count"] += 1
                grouped[key]["id"] = item.get("id")
                grouped[key]["created_at"] = item.get("created_at")
                grouped[key]["overall_score"] = item.get("overall_score")
                grouped[key]["band"] = item.get("band")
                grouped[key]["one_line_verdict"] = item.get("one_line_verdict")
                grouped[key]["resume_text"] = item.get("resume_text")

        total_unique = len(grouped) + HISTORICAL_UNIQUE_OFFSET
        items = list(grouped.values()) if unique_only else [
            dict(x, upload_count=1, first_created_at=x.get("created_at")) for x in raw_items
        ]

        if search:
            s_low = search.lower().strip()
            items = [
                x for x in items
                if s_low in (x.get("one_line_verdict") or "").lower()
                or s_low in (x.get("resume_text") or "").lower()
            ]
        if band and band != "all":
            items = [x for x in items if (x.get("band") or "").lower() == band.lower()]

        items.sort(key=lambda x: x.get("created_at", ""), reverse=True)
        total_filtered = len(items)
        if not search and (not band or band == "all"):
            total_filtered += HISTORICAL_UNIQUE_OFFSET if unique_only else HISTORICAL_ROASTS_OFFSET
        return items[clean_offset : clean_offset + clean_limit], total_filtered, total_unique, total_all

    if not _is_valid_uuid(suggestion_id):
        return False
    try:
        with _get_conn() as conn:
            with conn.cursor() as cur:
                # 1. Total all rows in DB (with lifetime offset)
                cur.execute("SELECT COUNT(*) AS c FROM roasts;")
                c_row = cur.fetchone()
                db_total_all = (c_row["c"] if isinstance(c_row, dict) and "c" in c_row else c_row[0]) if c_row else 0
                total_all = db_total_all + HISTORICAL_ROASTS_OFFSET

                # 2. Total unique resumes in DB (with lifetime offset)
                cur.execute(
                    """
                    SELECT COUNT(DISTINCT 
                        CASE 
                            WHEN resume_text IS NOT NULL AND TRIM(resume_text) != '' 
                            THEN md5(TRIM(LOWER(resume_text)))
                            ELSE md5(COALESCE(one_line_verdict, '') || COALESCE(overall_score::text, ''))
                        END
                    ) AS c FROM roasts;
                    """
                )
                u_row = cur.fetchone()
                db_total_unique = (u_row["c"] if isinstance(u_row, dict) and "c" in u_row else u_row[0]) if u_row else 0
                total_unique = db_total_unique + HISTORICAL_UNIQUE_OFFSET

                where_clauses = []
                params: list[Any] = []
                if search:
                    where_clauses.append("(one_line_verdict ILIKE %s OR resume_text ILIKE %s)")
                    s_pattern = f"%{search.strip()}%"
                    params.extend([s_pattern, s_pattern])
                if band and band != "all":
                    where_clauses.append("band = %s")
                    params.append(band.strip().lower())

                where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""

                if unique_only:
                    base_cte = """
                    WITH grouped AS (
                        SELECT 
                            CASE 
                                WHEN resume_text IS NOT NULL AND TRIM(resume_text) != '' 
                                THEN md5(TRIM(LOWER(resume_text)))
                                ELSE md5(COALESCE(one_line_verdict, '') || COALESCE(overall_score::text, ''))
                            END as dedup_key,
                            COUNT(*) as upload_count,
                            MAX(created_at) as latest_created_at,
                            MIN(created_at) as first_created_at,
                            (ARRAY_AGG(id ORDER BY created_at DESC))[1] as latest_id
                        FROM roasts
                        GROUP BY 1
                    ),
                    unique_roasts AS (
                        SELECT 
                            r.id,
                            r.overall_score,
                            r.band,
                            r.one_line_verdict,
                            r.resume_text,
                            r.created_at,
                            g.upload_count,
                            g.first_created_at,
                            g.latest_created_at
                        FROM grouped g
                        JOIN roasts r ON r.id = g.latest_id
                    )
                    """
                    # Total matching filter
                    cur.execute(f"{base_cte} SELECT COUNT(*) as c FROM unique_roasts {where_sql}", tuple(params))
                    cnt_row = cur.fetchone()
                    total_filtered = (cnt_row["c"] if isinstance(cnt_row, dict) and "c" in cnt_row else cnt_row[0]) if cnt_row else 0
                    if not search and (not band or band == "all"):
                        total_filtered += HISTORICAL_UNIQUE_OFFSET

                    # Paginated query
                    cur.execute(
                        f"""
                        {base_cte}
                        SELECT id, overall_score, band, one_line_verdict, resume_text, created_at, upload_count, first_created_at
                        FROM unique_roasts
                        {where_sql}
                        ORDER BY created_at DESC
                        LIMIT %s OFFSET %s
                        """,
                        tuple(params + [clean_limit, clean_offset]),
                    )
                    rows = cur.fetchall()
                else:
                    cur.execute(f"SELECT COUNT(*) as c FROM roasts {where_sql}", tuple(params))
                    cnt_row = cur.fetchone()
                    total_filtered = (cnt_row["c"] if isinstance(cnt_row, dict) and "c" in cnt_row else cnt_row[0]) if cnt_row else 0
                    if not search and (not band or band == "all"):
                        total_filtered += HISTORICAL_ROASTS_OFFSET

                    cur.execute(
                        f"""
                        SELECT id, overall_score, band, one_line_verdict, resume_text, created_at, 1 as upload_count, created_at as first_created_at
                        FROM roasts
                        {where_sql}
                        ORDER BY created_at DESC
                        LIMIT %s OFFSET %s
                        """,
                        tuple(params + [clean_limit, clean_offset]),
                    )
                    rows = cur.fetchall()

        result = []
        for r in rows:
            d = dict(r)
            if isinstance(d.get("id"), uuid.UUID):
                d["id"] = str(d["id"])
            if isinstance(d.get("created_at"), (datetime, date)):
                d["created_at"] = d["created_at"].isoformat()
            if isinstance(d.get("first_created_at"), (datetime, date)):
                d["first_created_at"] = d["first_created_at"].isoformat()
            result.append(d)
        return result, total_filtered, total_unique, total_all
    except Exception as e:
        print(f"[WARN] Error fetching paginated roasts: {e}")
        return [], 0, 0, 0


def get_recent_roasts(limit: int = 20) -> list[dict]:
    """Retrieve recently uploaded roasts for admin review (backwards compatible)."""
    roasts, _, _, _ = get_roasts_paginated(limit=limit, offset=0, unique_only=False)
    return roasts


# ---------------------------------------------------------------------------
# Suggestion Box Helpers (Section 3)
# ---------------------------------------------------------------------------

def save_suggestion(
    *,
    text: str,
    category: str = "feedback",
    email: Optional[str] = None,
    user_id: Optional[str] = None,
    device_fingerprint: Optional[str] = None,
) -> dict:
    """Save user product suggestion, feature request, or feedback."""
    sug_id = str(uuid4())
    now_utc = datetime.now(timezone.utc).isoformat()
    clean_text = text.strip()[:2000]
    clean_cat = (category or "feedback").strip().lower()
    if clean_cat not in {"feature", "bug", "feedback", "other"}:
        clean_cat = "feedback"
    clean_email = email.strip()[:150] if email else None

    entry = {
        "id": sug_id,
        "text": clean_text,
        "category": clean_cat,
        "email": clean_email,
        "user_id": user_id,
        "status": "new",
        "device_fingerprint": device_fingerprint,
        "created_at": now_utc,
    }

    if not DATABASE_URL:
        _suggestions_memory.insert(0, entry)
        return entry

    with _get_conn() as conn:
        with conn.cursor() as cur:
            valid_user_uuid = user_id if _is_valid_uuid(user_id) else None
            cur.execute(
                """
                INSERT INTO suggestions (id, text, category, email, user_id, status, device_fingerprint, created_at)
                VALUES (%s, %s, %s, %s, %s, 'new', %s, %s)
                RETURNING *
                """,
                (sug_id, clean_text, clean_cat, clean_email, valid_user_uuid, device_fingerprint, now_utc),
            )
            row = cur.fetchone()
        conn.commit()

    d = dict(row)
    if isinstance(d.get("id"), uuid.UUID):
        d["id"] = str(d["id"])
    if isinstance(d.get("user_id"), uuid.UUID):
        d["user_id"] = str(d["user_id"])
    if isinstance(d.get("created_at"), (datetime, date)):
        d["created_at"] = d["created_at"].isoformat()
    return d


def get_suggestions(limit: int = 50, status: Optional[str] = None) -> list[dict]:
    """Retrieve suggestions list sorted newest-first, optionally filtered by status."""
    if not DATABASE_URL:
        results = _suggestions_memory
        if status:
            results = [s for s in results if s.get("status") == status]
        return results[:limit]

    if not _is_valid_uuid(suggestion_id):
        return False
    try:
        with _get_conn() as conn:
            with conn.cursor() as cur:
                if status:
                    cur.execute(
                        "SELECT * FROM suggestions WHERE status = %s ORDER BY created_at DESC LIMIT %s",
                        (status, limit),
                    )
                else:
                    cur.execute(
                        "SELECT * FROM suggestions ORDER BY created_at DESC LIMIT %s",
                        (limit,),
                    )
                rows = cur.fetchall()

        results = []
        for r in rows:
            d = dict(r)
            if isinstance(d.get("id"), uuid.UUID):
                d["id"] = str(d["id"])
            if isinstance(d.get("user_id"), uuid.UUID):
                d["user_id"] = str(d["user_id"])
            if isinstance(d.get("created_at"), (datetime, date)):
                d["created_at"] = d["created_at"].isoformat()
            results.append(d)
        return results
    except Exception as e:
        print(f"[WARN] Error fetching suggestions: {e}")
        return []


def update_suggestion_status(suggestion_id: str, status: str) -> bool:
    """Update status of a suggestion ('new' | 'reviewed' | 'planned' | 'done' | 'not-planned')."""
    clean_status = status.strip().lower()
    valid_statuses = {"new", "reviewed", "planned", "done", "not-planned"}
    if clean_status not in valid_statuses:
        return False

    if not DATABASE_URL:
        for s in _suggestions_memory:
            if s.get("id") == suggestion_id:
                s["status"] = clean_status
                return True
        return False

    if not _is_valid_uuid(suggestion_id):
        return False
    try:
        with _get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE suggestions SET status = %s WHERE id = %s RETURNING id",
                    (clean_status, suggestion_id),
                )
                updated = cur.fetchone()
            conn.commit()
        return bool(updated)
    except Exception as e:
        print(f"[WARN] Error updating suggestion status: {e}")
        return False


def get_suggestion_count() -> int:
    """Return total count of suggestions."""
    if not DATABASE_URL:
        return len(_suggestions_memory)
    if not _is_valid_uuid(suggestion_id):
        return False
    try:
        with _get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) AS total FROM suggestions")
                row = cur.fetchone()
                return (row["total"] if row and "total" in row else 0) or 0
    except Exception:
        return len(_suggestions_memory)




