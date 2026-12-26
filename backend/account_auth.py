"""Local account authentication for Vikas Drishti (SQLite).

* Passwords: salted PBKDF2-SHA256. Older hashes still verify and are upgraded at
  the next successful sign in.
* Sign in is rate limited per username and per client address.
* Email verification by one-time code is used when SMTP is configured; otherwise
  accounts are activated immediately (development / demo mode).
* The user's role is always read from the database.
"""
from __future__ import annotations

import hashlib
import logging
import math
import secrets
import sqlite3
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

from backend import otp_email
from backend.permissions import NGO_VIEWER, normalize_role
from backend.validation import (clean_username, normalize_contact, validate_confirmation,
                                validate_password, validate_username)

log = logging.getLogger(__name__)

# Resolve the account database relative to this project, not the process CWD.
# Streamlit reruns and alternate launch shortcuts must always use the same DB.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DB_PATH = PROJECT_ROOT / 'data' / 'vikas_drishti_accounts.db'

PBKDF2_ITERATIONS = 600_000
LEGACY_ITERATIONS = 180_000
LOGIN_INPUT_LIMIT = 1024          # longer sign-in input is rejected before hashing

MAX_FAILED_LOGINS = 5             # per username
MAX_FAILED_LOGINS_PER_CLIENT = 30
FAILURE_WINDOW_SECONDS = 15 * 60
LOCKOUT_SECONDS = 15 * 60

SESSION_TTL_SECONDS = 7 * 24 * 3600

OTP_TTL_SECONDS = 5 * 60
OTP_MAX_ATTEMPTS = 5
OTP_RESEND_COOLDOWN_SECONDS = 60
OTP_MAX_RESENDS = 5
PENDING_TTL_SECONDS = 30 * 60
MAX_CODE_EMAILS = 6               # per address per FAILURE_WINDOW_SECONDS, even after Cancel

BAD_CREDENTIALS = 'The username or password is incorrect.'
SERVICE_ERROR = 'The account service is temporarily unavailable. Please try again.'

_now = time.time                  # replaced in tests
_schema_lock = threading.Lock()
_schema_ready: set[str] = set()


class AuthError(RuntimeError):
    """The account database could not be read or written."""


@dataclass
class Result:
    ok: bool
    message: str
    errors: dict = field(default_factory=dict)   # field name -> inline message
    account: dict | None = None                  # {'username', 'role'} once signed in
    pending_token: str | None = None             # set while email verification is outstanding


# ───────────────────────── database ─────────────────────────
def _columns(con, table):
    return {row[1] for row in con.execute(f'PRAGMA table_info({table})')}


def _backup_before_upgrade(con):
    """Keep a copy of an existing account database before its first schema change."""
    columns = _columns(con, 'accounts')
    if not columns or 'contact_normalized' in columns:
        return
    target = DB_PATH.with_name(DB_PATH.stem + '.pre-auth-upgrade.db')
    if target.exists():
        return
    backup = sqlite3.connect(target)
    try:
        con.backup(backup)
    finally:
        backup.close()


def _migrate(con):
    """Additive, repeatable schema setup. Never deletes accounts or changes roles
    (apart from the existing NGO/Viewer merge)."""
    _backup_before_upgrade(con)
    con.execute('BEGIN IMMEDIATE')
    con.execute("""CREATE TABLE IF NOT EXISTS accounts (
        id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL, contact TEXT UNIQUE NOT NULL,
        contact_type TEXT NOT NULL, verified INTEGER NOT NULL DEFAULT 1,
        role TEXT NOT NULL DEFAULT 'NGO / Viewer', created_at TEXT DEFAULT CURRENT_TIMESTAMP)""")
    if 'contact_normalized' not in _columns(con, 'accounts'):
        con.execute('ALTER TABLE accounts ADD COLUMN contact_normalized TEXT')
        seen = set()
        for row_id, contact, kind in con.execute('SELECT id,contact,contact_type FROM accounts ORDER BY id').fetchall():
            key = _contact_key(contact, kind)
            if key not in seen:       # older duplicates are kept; only the first is indexed
                seen.add(key)
                con.execute('UPDATE accounts SET contact_normalized=? WHERE id=?', (key, row_id))
    con.execute('CREATE UNIQUE INDEX IF NOT EXISTS ux_accounts_contact_normalized '
                'ON accounts(contact_normalized) WHERE contact_normalized IS NOT NULL')
    # Server-side login sessions so a browser refresh does not sign the user out.
    con.execute("""CREATE TABLE IF NOT EXISTS login_sessions (
        token_hash TEXT PRIMARY KEY, username TEXT NOT NULL, expires_at REAL NOT NULL)""")
    con.execute("""CREATE TABLE IF NOT EXISTS login_attempts (
        key TEXT PRIMARY KEY, failures INTEGER NOT NULL, window_start REAL NOT NULL,
        locked_until REAL NOT NULL DEFAULT 0)""")
    con.execute("""CREATE TABLE IF NOT EXISTS pending_registrations (
        pending_hash TEXT PRIMARY KEY, username TEXT NOT NULL, password_hash TEXT NOT NULL,
        contact TEXT NOT NULL, otp_hash TEXT NOT NULL, otp_expires_at REAL NOT NULL,
        attempts INTEGER NOT NULL DEFAULT 0, resends INTEGER NOT NULL DEFAULT 0,
        last_sent_at REAL NOT NULL, expires_at REAL NOT NULL)""")
    # NGO and Viewer are one merged role: migrate any older account rows.
    con.execute("UPDATE accounts SET role=? WHERE lower(role) IN ('ngo','viewer','ngo & viewer','ngo/viewer','ngo and viewer')", (NGO_VIEWER,))
    con.commit()


@contextmanager
def _connect(write=False):
    """Open, yield and always close a connection; `write` takes the write lock up
    front so check-then-insert sequences cannot race."""
    con = None
    try:
        DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        existed = DB_PATH.exists()
        con = sqlite3.connect(DB_PATH, timeout=10, isolation_level=None)
        with _schema_lock:
            if not existed or str(DB_PATH) not in _schema_ready:
                _migrate(con)
                _schema_ready.add(str(DB_PATH))
        if write:
            con.execute('BEGIN IMMEDIATE')
        yield con
        if con.in_transaction:
            con.commit()
    except (sqlite3.Error, OSError) as exc:
        log.error('Account database error: %s', exc)
        raise AuthError(SERVICE_ERROR) from exc
    finally:
        if con is not None:
            con.close()           # an uncommitted transaction is rolled back


# ───────────────────────── hashing ─────────────────────────
def _pbkdf2(password, salt, iterations):
    return hashlib.pbkdf2_hmac('sha256', password.encode(), salt.encode(), iterations).hex()


def _hash(password):
    salt = secrets.token_hex(16)
    return f'pbkdf2_sha256${PBKDF2_ITERATIONS}${salt}${_pbkdf2(password, salt, PBKDF2_ITERATIONS)}'


def _check(password, stored):
    try:
        parts = stored.split('$')
        if len(parts) == 4 and parts[0] == 'pbkdf2_sha256':
            iterations, salt, digest = int(parts[1]), parts[2], parts[3]
        else:                                             # original "salt$digest" format
            salt, digest = parts
            iterations = LEGACY_ITERATIONS
        ok = secrets.compare_digest(_pbkdf2(password, salt, iterations), digest)
        if iterations < PBKDF2_ITERATIONS:                # keep response time uniform
            _pbkdf2(password, salt, PBKDF2_ITERATIONS - iterations)
        return ok
    except Exception:
        return False


def _needs_rehash(stored):
    return not stored.startswith(f'pbkdf2_sha256${PBKDF2_ITERATIONS}$')


def _token_hash(token):
    return hashlib.sha256((token or '').encode()).hexdigest()


# ───────────────────────── registration ─────────────────────────
def _contact_key(contact, kind):
    value, _ = normalize_contact(contact, kind)
    return value or (contact or '').strip().lower()


def _duplicates(con, username, contact, contact_type):
    """Field errors for a username / contact already taken or awaiting verification."""
    errors = {}
    con.execute('DELETE FROM pending_registrations WHERE expires_at < ?', (_now(),))
    if (con.execute('SELECT 1 FROM accounts WHERE lower(username)=lower(?)', (username,)).fetchone()
            or con.execute('SELECT 1 FROM pending_registrations WHERE lower(username)=lower(?)', (username,)).fetchone()):
        errors['username'] = 'That username is already taken.'
    if (con.execute('SELECT 1 FROM accounts WHERE contact_normalized=? OR lower(contact)=?', (contact, contact)).fetchone()
            or con.execute('SELECT 1 FROM pending_registrations WHERE contact=?', (contact,)).fetchone()):
        noun = 'phone number' if contact_type == 'Phone' else 'email address'
        errors['contact'] = f'That {noun} is already registered.'
    return errors


def _allow_code_email(con, contact):
    """Count one verification email to `contact`; False once the address has had enough."""
    now, key = _now(), 'mail:' + contact
    row = con.execute('SELECT failures,window_start FROM login_attempts WHERE key=?', (key,)).fetchone()
    sent, start = row if row and now - row[1] <= FAILURE_WINDOW_SECONDS else (0, now)
    if sent >= MAX_CODE_EMAILS:
        return False
    con.execute('INSERT OR REPLACE INTO login_attempts(key,failures,window_start,locked_until) VALUES(?,?,?,0)',
                (key, sent + 1, start))
    return True


TOO_MANY_EMAILS = 'Too many codes were sent to this address. Please try again in 15 minutes.'


def validate_registration(username, password, confirm, contact, contact_type):
    """Return (clean username, normalised contact, field errors) without touching the database."""
    name = clean_username(username)
    normalised, contact_error = normalize_contact(contact, contact_type)
    errors = {
        'username': validate_username(name),
        'password': validate_password(password, name),
        'confirm': validate_confirmation(password, confirm),
        'contact': contact_error,
    }
    return name, normalised, {k: v for k, v in errors.items() if v}


def registration_mode(contact_type='Email'):
    """'otp' (verify by email), 'blocked' (strict mode cannot verify) or 'immediate'."""
    required = otp_email.verification_required()
    if contact_type == 'Email' and otp_email.smtp_configured():
        return 'otp'
    return 'blocked' if required else 'immediate'


def _new_otp():
    return f'{secrets.randbelow(1_000_000):06d}'


def register(username, password, confirm, contact, contact_type='Email') -> Result:
    """Validate and create an account, or start email verification. The role is
    fixed to NGO / Viewer: nothing the caller sends can choose it."""
    contact_type = 'Phone' if contact_type == 'Phone' else 'Email'
    name, contact_value, errors = validate_registration(username, password, confirm, contact, contact_type)
    if errors:
        return Result(False, 'Please correct the highlighted fields.', errors)
    mode = registration_mode(contact_type)
    if mode == 'blocked':
        return Result(False, 'Registration requires email verification. Choose Email, or ask the '
                             'administrator to check the email (SMTP) settings.')
    password_hash = _hash(password)
    code, token = _new_otp(), secrets.token_urlsafe(32)
    with _connect(write=True) as con:
        errors = _duplicates(con, name, contact_value, contact_type)
        if errors:
            return Result(False, ' '.join(errors.values()), errors)
        if mode == 'immediate':
            _insert_account(con, name, password_hash, contact_value, contact_type, verified=0)
            return Result(True, 'Account created successfully.',
                          account={'username': name, 'role': NGO_VIEWER})
        if not _allow_code_email(con, contact_value):
            return Result(False, TOO_MANY_EMAILS)
        now = _now()
        con.execute('INSERT INTO pending_registrations(pending_hash,username,password_hash,contact,otp_hash,'
                    'otp_expires_at,last_sent_at,expires_at) VALUES(?,?,?,?,?,?,?,?)',
                    (_token_hash(token), name, password_hash, contact_value, _hash(code),
                     now + OTP_TTL_SECONDS, now, now + PENDING_TTL_SECONDS))
    if not otp_email.send_otp_email(contact_value, code, OTP_TTL_SECONDS // 60):
        cancel_pending(token)
        return Result(False, 'We could not send the verification email, so no account was created. '
                             'Please try again later.')
    return Result(True, f'A 6-digit code was sent to {contact_value}.', pending_token=token)


def _insert_account(con, username, password_hash, contact, contact_type, *, verified):
    """`verified` records whether the contact was proven; it does not gate sign in."""
    con.execute('INSERT INTO accounts(username,password_hash,contact,contact_type,verified,role,contact_normalized) '
                'VALUES(?,?,?,?,?,?,?)',
                (username, password_hash, contact, contact_type, verified, NGO_VIEWER, contact))


def create_account(username, password, contact, contact_type='Email'):
    """Backward-compatible wrapper returning (ok, message)."""
    result = register(username, password, password, contact, contact_type)
    if result.ok:
        return True, result.message
    return False, ' '.join(result.errors.values()) or result.message


# ───────────────────────── email verification ─────────────────────────
def _pending(con, token):
    return con.execute('SELECT username,password_hash,contact,otp_hash,otp_expires_at,attempts,resends,'
                       'last_sent_at,expires_at FROM pending_registrations WHERE pending_hash=?',
                       (_token_hash(token),)).fetchone()


PENDING_GONE = 'This registration has expired. Please create the account again.'


def verify_otp(token, code) -> Result:
    code = (code or '').strip()
    if not (len(code) == 6 and code.isascii() and code.isdigit()):
        return Result(False, 'Enter the 6-digit code from your email.', pending_token=token)
    with _connect(write=True) as con:
        row = _pending(con, token)
        if not row or row[8] < _now():
            return Result(False, PENDING_GONE)
        username, password_hash, contact, otp_hash, otp_expires, attempts = row[:6]
        if otp_expires < _now():
            return Result(False, 'That code has expired. Select "Resend code" to get a new one.', pending_token=token)
        if attempts >= OTP_MAX_ATTEMPTS:
            return Result(False, 'Too many incorrect attempts. Select "Resend code" to get a new one.', pending_token=token)
        if not _check(code, otp_hash):
            attempts += 1
            con.execute('UPDATE pending_registrations SET attempts=? WHERE pending_hash=?', (attempts, _token_hash(token)))
            left = OTP_MAX_ATTEMPTS - attempts
            message = (f'Incorrect code. {left} attempt(s) left.' if left
                       else 'Too many incorrect attempts. Select "Resend code" to get a new one.')
            return Result(False, message, pending_token=token)
        con.execute('DELETE FROM pending_registrations WHERE pending_hash=?', (_token_hash(token),))
        if _duplicates(con, username, contact, 'Email'):
            return Result(False, 'That username or email address has since been registered.')
        _insert_account(con, username, password_hash, contact, 'Email', verified=1)
    return Result(True, 'Email verified. Your account is now active.',
                  account={'username': username, 'role': NGO_VIEWER})


def resend_otp(token) -> Result:
    with _connect(write=True) as con:
        row = _pending(con, token)
        if not row or row[8] < _now():
            return Result(False, PENDING_GONE)
        contact, resends, last_sent = row[2], row[6], row[7]
        wait = math.ceil(last_sent + OTP_RESEND_COOLDOWN_SECONDS - _now())
        if wait > 0:
            return Result(False, f'Please wait {wait} seconds before requesting another code.', pending_token=token)
        if resends >= OTP_MAX_RESENDS:
            return Result(False, 'The resend limit has been reached. Please try again later.', pending_token=token)
        if not _allow_code_email(con, contact):
            return Result(False, TOO_MANY_EMAILS, pending_token=token)
        con.execute('UPDATE pending_registrations SET last_sent_at=?, resends=resends+1 WHERE pending_hash=?',
                    (_now(), _token_hash(token)))
    code = _new_otp()
    if not otp_email.send_otp_email(contact, code, OTP_TTL_SECONDS // 60):
        return Result(False, 'We could not send a new code. Please try again later.', pending_token=token)
    with _connect(write=True) as con:
        now = _now()
        con.execute('UPDATE pending_registrations SET otp_hash=?, otp_expires_at=?, attempts=0, expires_at=? '
                    'WHERE pending_hash=?', (_hash(code), now + OTP_TTL_SECONDS, now + PENDING_TTL_SECONDS,
                                             _token_hash(token)))
    return Result(True, f'A new code was sent to {contact}.', pending_token=token)


def cancel_pending(token):
    with _connect(write=True) as con:
        con.execute('DELETE FROM pending_registrations WHERE pending_hash=?', (_token_hash(token),))


def _resume_pending(username, password):
    """A correct password for an unverified registration reopens the code screen."""
    with _connect() as con:
        row = con.execute('SELECT pending_hash,password_hash FROM pending_registrations '
                          'WHERE username=? AND expires_at>=?', (username, _now())).fetchone()
    if not row or not _check(password, row[1]):
        return None
    token = secrets.token_urlsafe(32)
    with _connect(write=True) as con:
        con.execute('UPDATE pending_registrations SET pending_hash=? WHERE pending_hash=?', (_token_hash(token), row[0]))
    return token


# ───────────────────────── sign in ─────────────────────────
def _attempt_keys(username, client_id):
    keys = [('user:' + username.casefold(), MAX_FAILED_LOGINS)]
    if client_id:
        keys.append(('client:' + client_id, MAX_FAILED_LOGINS_PER_CLIENT))
    return keys


def _reserve_attempt(username, client_id):
    """Count the attempt BEFORE checking the password, so parallel guesses cannot
    slip past the limit. Returns seconds remaining if locked, else 0."""
    now = _now()
    with _connect(write=True) as con:
        con.execute('DELETE FROM login_attempts WHERE locked_until < ? AND window_start < ?',
                    (now, now - FAILURE_WINDOW_SECONDS))
        keys = _attempt_keys(username, client_id)
        for key, _ in keys:
            row = con.execute('SELECT locked_until FROM login_attempts WHERE key=?', (key,)).fetchone()
            if row and row[0] > now:
                return row[0] - now
        for key, limit in keys:
            row = con.execute('SELECT failures,window_start,locked_until FROM login_attempts WHERE key=?', (key,)).fetchone()
            failures, start = (row[0], row[1]) if row else (0, now)
            if row and (row[2] or now - start > FAILURE_WINDOW_SECONDS):   # lock served / window over
                failures, start = 0, now
            failures += 1
            con.execute('INSERT OR REPLACE INTO login_attempts(key,failures,window_start,locked_until) VALUES(?,?,?,?)',
                        (key, failures, start, now + LOCKOUT_SECONDS if failures >= limit else 0))
    return 0


def _release_attempt(username, client_id):
    """A correct password clears the username counter and refunds the client's attempt."""
    with _connect(write=True) as con:
        con.execute('DELETE FROM login_attempts WHERE key=?', ('user:' + username.casefold(),))
        if client_id:
            con.execute('UPDATE login_attempts SET failures=max(failures-1,0), locked_until=0 WHERE key=?',
                        ('client:' + client_id,))


def _locked_message(seconds):
    return f'Too many failed sign-in attempts. Try again in {max(1, math.ceil(seconds / 60))} minute(s).'


_DUMMY_HASHES: dict[int, str] = {}


def _dummy_hash():
    if PBKDF2_ITERATIONS not in _DUMMY_HASHES:
        _DUMMY_HASHES[PBKDF2_ITERATIONS] = _hash(secrets.token_hex(16))
    return _DUMMY_HASHES[PBKDF2_ITERATIONS]


def login(username, password, client_id=None) -> Result:
    name = clean_username(username)
    errors = {}
    if not name:
        errors['username'] = 'Enter your username.'
    if not password:                 # passwords are never trimmed
        errors['password'] = 'Enter your password.'
    if errors:
        return Result(False, 'Enter your username and password.', errors)
    if len(name) > LOGIN_INPUT_LIMIT or len(password) > LOGIN_INPUT_LIMIT:
        return Result(False, BAD_CREDENTIALS)
    locked = _reserve_attempt(name, client_id)
    if locked:
        return Result(False, _locked_message(locked))
    with _connect() as con:
        row = con.execute('SELECT username,password_hash,role FROM accounts WHERE username=?', (name,)).fetchone()
    # Unknown usernames still pay the hashing cost, and get the same message.
    valid = _check(password, row[1] if row else _dummy_hash()) and row is not None
    if not valid:
        token = None if row else _resume_pending(name, password)
        if token:
            _release_attempt(name, client_id)
            return Result(False, 'Verify your email address to finish creating this account.', pending_token=token)
        return Result(False, BAD_CREDENTIALS)
    _release_attempt(name, client_id)
    if _needs_rehash(row[1]):
        with _connect(write=True) as con:
            con.execute('UPDATE accounts SET password_hash=? WHERE username=? AND password_hash=?',
                        (_hash(password), row[0], row[1]))
    return Result(True, 'Signed in successfully.', account={'username': row[0], 'role': normalize_role(row[2])})


def authenticate(username, password, client_id=None):
    """Backward-compatible wrapper returning (ok, message, account)."""
    result = login(username, password, client_id)
    return result.ok, result.message, result.account


def get_account_role(username):
    """Authoritative, normalized role for a username straight from the account database
    (None if the account does not exist). The app re-checks this on every run so a
    session value can never grant more than the stored account role."""
    with _connect() as con:
        row = con.execute('SELECT role FROM accounts WHERE username=?', (clean_username(username),)).fetchone()
    return normalize_role(row[0]) if row else None


def ensure_demo_accounts():
    """Create predictable local demo logins once; never overwrite an existing account."""
    demo_accounts = [
        ("admin", "Admin@123", "Administrator"),
        ("administrator", "Admin@123", "Administrator"),
        ("viewer", "Viewer@123", NGO_VIEWER),
        ("ngo", "Ngo@123", NGO_VIEWER),
        ("officer1", "officer123", "Government Officer"),
        ("dataanalyst", "Analyst@123", "Data Analyst"),
    ]
    with _connect() as con:
        existing = {row[0] for row in con.execute('SELECT username FROM accounts')}
    missing = [a for a in demo_accounts if a[0] not in existing]
    if not missing:
        return
    with _connect(write=True) as con:
        for username, password, role in missing:
            contact = f"{username}@demo.vikasdrishti.local"
            con.execute('INSERT OR IGNORE INTO accounts(username,password_hash,contact,contact_type,verified,role,'
                        'contact_normalized) VALUES(?,?,?,?,1,?,?)',
                        (username, _hash(password), contact, 'Email', role, contact))


# ───────────── persistent login sessions (survive browser refresh) ─────────────
def create_login_session(username):
    """Create a random session token for an existing account. Only its hash is stored."""
    token = secrets.token_urlsafe(32)
    with _connect(write=True) as con:
        con.execute('DELETE FROM login_sessions WHERE expires_at < ?', (_now(),))
        con.execute('INSERT INTO login_sessions(token_hash,username,expires_at) VALUES(?,?,?)',
                    (_token_hash(token), clean_username(username), _now() + SESSION_TTL_SECONDS))
    return token


def username_for_session(token):
    """Return the username for a valid, unexpired session token, else None."""
    if not token:
        return None
    with _connect() as con:
        row = con.execute('SELECT username,expires_at FROM login_sessions WHERE token_hash=?',
                          (_token_hash(token),)).fetchone()
    if not row or row[1] < _now():
        return None
    return row[0]


def delete_login_session(token):
    """Invalidate a session token (used by Logout)."""
    if not token:
        return
    with _connect(write=True) as con:
        con.execute('DELETE FROM login_sessions WHERE token_hash=?', (_token_hash(token),))
