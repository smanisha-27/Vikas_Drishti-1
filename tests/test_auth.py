"""Validation, account, sign-in, session, OTP and migration tests."""
import hashlib
import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest

from backend import account_auth as auth
from backend import otp_email
from backend import validation as v
from backend.permissions import NGO_VIEWER, PermissionDenied, can, require

GOOD = "Str0ng!Pass9"


def make(username="alice", contact="alice@example.com", kind="Email", password=GOOD):
    return auth.register(username, password, password, contact, kind)


def rows(sql, *args):
    con = sqlite3.connect(auth.DB_PATH)
    try:
        return con.execute(sql, args).fetchall()
    finally:
        con.close()


# ───────── sign-in input ─────────
@pytest.mark.parametrize("username,password,field", [("", "x", "username"), ("   ", "x", "username"), ("bob", "", "password")])
def test_login_empty_fields(username, password, field):
    result = auth.login(username, password)
    assert not result.ok and field in result.errors and result.account is None


def test_correct_login_trims_username_only():
    make()
    assert auth.login("  alice  ", GOOD).account == {"username": "alice", "role": NGO_VIEWER}
    assert not auth.login("alice", GOOD + " ").ok
    assert not auth.login("alice", " " + GOOD).ok


def test_password_with_outer_spaces_is_kept_as_typed():
    make(password="  Str0ng!Pass9  ")
    assert auth.login("alice", "  Str0ng!Pass9  ").ok
    assert not auth.login("alice", "Str0ng!Pass9").ok


def test_wrong_password_and_unknown_user_look_identical():
    make()
    wrong, unknown = auth.login("alice", "Wrong!Pass1"), auth.login("nobody", "Wrong!Pass1")
    assert not wrong.ok and not unknown.ok
    assert wrong.message == unknown.message == auth.BAD_CREDENTIALS


def test_sql_injection_is_inert():
    make()
    assert not auth.login("alice' OR '1'='1", GOOD).ok
    assert not auth.login("alice", "' OR '1'='1").ok


# ───────── registration rules ─────────
@pytest.mark.parametrize("username", ["", "ab", "a" * 31, "has space", "bad!name", "né", "semi;colon", "a.b"])
def test_invalid_usernames(username):
    assert "username" in make(username=username).errors


@pytest.mark.parametrize("username", ["abc", "a" * 30, "Ward_7-officer", "  padded  "])
def test_valid_usernames(username):
    assert v.validate_username(username) is None


@pytest.mark.parametrize("password,expected", [
    ("", "required"), ("Ab1!", "at least 8"), ("A1!a" + "x" * 125, "at most 128"),
    ("str0ng!pass", "uppercase"), ("STR0NG!PASS", "lowercase"), ("Strong!Pass", "digit"),
    ("Str0ngPass9", "special"), ("xxALICE9!a", "username"),
])
def test_weak_passwords(password, expected):
    assert expected in auth.register("alice", password, password, "a@example.com").errors["password"]


def test_length_limits_are_inclusive():
    assert v.validate_password("Ab1!abcd") is None
    assert v.validate_password("Ab1!" + "x" * 124) is None


def test_password_mismatch_and_missing_confirmation():
    assert auth.register("alice", GOOD, GOOD + "x", "a@example.com").errors["confirm"] == "Passwords do not match."
    assert "confirm" in auth.register("alice", GOOD, "", "a@example.com").errors


def test_strength_meter():
    assert v.password_strength("")[0] == 0
    assert v.password_strength("abc")[1] == "Weak"
    assert v.password_strength("Str0ng!P")[1] == "Strong"
    assert v.password_strength(GOOD)[1] == "Very strong"


@pytest.mark.parametrize("email", ["", "plain", "a@", "@b.com", "a b@example.com", "a@@example.com", "a@nodot"])
def test_invalid_email(email):
    assert "contact" in make(contact=email).errors


def test_email_is_normalised_and_unique():
    assert make(contact="  Alice@Example.COM ").ok
    assert rows("SELECT contact FROM accounts WHERE username='alice'") == [("alice@example.com",)]
    assert "contact" in make("bob", "ALICE@example.com").errors


@pytest.mark.parametrize("phone", ["", "12345", "abcdefghij", "0000000000", "+91 12345", "98765-43210x", "+999999999999999"])
def test_invalid_phone(phone):
    assert "contact" in make(contact=phone, kind="Phone").errors


@pytest.mark.parametrize("typed,stored", [
    ("9876543210", "+919876543210"), ("098765 43210", "+919876543210"), ("+91 98765-43210", "+919876543210"),
    ("+1 (415) 555-2671", "+14155552671"), ("+44 20 7946 0958", "+442079460958"),
])
def test_phone_normalisation(typed, stored):
    assert v.normalize_phone(typed) == (stored, None)


def test_duplicate_phone_in_another_format():
    assert make(contact="9876543210", kind="Phone").ok
    assert "contact" in make("bob", "+91 98765 43210", "Phone").errors


def test_duplicate_username_ignores_case():
    assert make().ok
    for name in ("alice", "ALICE", " alice "):
        assert "username" in make(name, "other@example.com").errors
    assert len(rows("SELECT 1 FROM accounts")) == 1


def test_concurrent_registration_creates_one_account():
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(lambda _: make(), range(8)))
    assert sum(r.ok for r in results) == 1 and len(rows("SELECT 1 FROM accounts")) == 1


# ───────── storage and roles ─────────
def test_only_salted_pbkdf2_hashes_are_stored():
    make()
    make("bob", "bob@example.com")
    stored = [r[0] for r in rows("SELECT password_hash FROM accounts")]
    assert all(h.startswith("pbkdf2_sha256$") and GOOD not in h for h in stored)
    assert stored[0] != stored[1]


def test_production_work_factor(monkeypatch):
    monkeypatch.undo()
    assert auth.PBKDF2_ITERATIONS >= 600_000


def test_new_accounts_are_restricted():
    result = make()
    assert result.account["role"] == auth.get_account_role("alice") == NGO_VIEWER
    assert not can(result.account["role"], "admin_operation")
    with pytest.raises(PermissionDenied):
        require(auth.get_account_role("alice"), "send_notification")


def test_demo_accounts_work_and_are_not_overwritten():
    auth.ensure_demo_accounts()
    before = rows("SELECT * FROM accounts ORDER BY id")
    auth.ensure_demo_accounts()
    assert rows("SELECT * FROM accounts ORDER BY id") == before and len(before) == 6
    for user, password in [("admin", "Admin@123"), ("administrator", "Admin@123"), ("viewer", "Viewer@123"),
                           ("ngo", "Ngo@123"), ("officer1", "officer123"), ("dataanalyst", "Analyst@123")]:
        assert auth.login(user, password).ok, user


# ───────── rate limiting ─────────
def test_lockout_after_repeated_failures_then_recovers(clock):
    make()
    for _ in range(auth.MAX_FAILED_LOGINS):
        assert auth.login("alice", "bad").message == auth.BAD_CREDENTIALS
    locked = auth.login("alice", GOOD)
    assert not locked.ok and "Too many" in locked.message
    assert not auth.login("ALICE", GOOD).ok
    clock.advance(auth.LOCKOUT_SECONDS + 1)
    assert auth.login("alice", GOOD).ok


def test_unknown_usernames_lock_the_same_way(clock):
    for _ in range(auth.MAX_FAILED_LOGINS):
        auth.login("ghost", "bad")
    assert "Too many" in auth.login("ghost", "bad").message


def test_success_resets_the_counter(clock):
    make()
    for _ in range(3):
        for _ in range(auth.MAX_FAILED_LOGINS - 1):
            auth.login("alice", "bad")
        assert auth.login("alice", GOOD).ok


def test_old_failures_age_out(clock):
    make()
    for _ in range(auth.MAX_FAILED_LOGINS - 1):
        auth.login("alice", "bad")
    clock.advance(auth.FAILURE_WINDOW_SECONDS + 1)
    auth.login("alice", "bad")
    assert auth.login("alice", GOOD).ok


def test_one_client_cannot_spray_many_usernames(clock):
    make()
    for i in range(auth.MAX_FAILED_LOGINS_PER_CLIENT):
        auth.login(f"user{i}", "bad", "203.0.113.5")
    assert "Too many" in auth.login("alice", GOOD, "203.0.113.5").message
    assert auth.login("alice", GOOD, "203.0.113.9").ok


def test_parallel_guesses_cannot_exceed_the_limit():
    make()
    with ThreadPoolExecutor(10) as pool:
        results = list(pool.map(lambda _: auth.login("alice", "bad"), range(20)))
    assert sum(r.message == auth.BAD_CREDENTIALS for r in results) == auth.MAX_FAILED_LOGINS


# ───────── sessions ─────────
def test_session_persists_and_stores_only_a_hash():
    make()
    token = auth.create_login_session("alice")
    assert auth.username_for_session(token) == "alice"
    assert rows("SELECT token_hash FROM login_sessions")[0][0] == hashlib.sha256(token.encode()).hexdigest()


def test_session_expires(clock):
    make()
    token = auth.create_login_session("alice")
    clock.advance(auth.SESSION_TTL_SECONDS + 1)
    assert auth.username_for_session(token) is None


def test_logout_invalidates_only_that_session():
    make()
    first, second = auth.create_login_session("alice"), auth.create_login_session("alice")
    auth.delete_login_session(first)
    assert auth.username_for_session(first) is None and auth.username_for_session(second) == "alice"
    assert auth.username_for_session("forged") is None and auth.username_for_session("") is None


# ───────── email verification ─────────
def test_no_account_until_code_is_verified(outbox):
    result = make()
    assert result.ok and result.account is None and result.pending_token
    assert outbox[0][0] == "alice@example.com" and len(outbox[0][1]) == 6
    assert auth.get_account_role("alice") is None
    assert outbox[0][1] not in str(rows("SELECT * FROM pending_registrations"))
    verified = auth.verify_otp(result.pending_token, outbox[0][1])
    assert verified.ok and verified.account["role"] == NGO_VIEWER
    assert rows("SELECT verified FROM accounts") == [(1,)]
    assert auth.login("alice", GOOD).ok
    assert not auth.verify_otp(result.pending_token, outbox[0][1]).ok     # single use


def test_pending_registration_reserves_name_and_email(outbox):
    make()
    assert "username" in make(contact="other@example.com").errors
    assert "contact" in make("bob").errors


def test_wrong_codes_are_limited(outbox):
    token = make().pending_token
    wrong = "000000" if outbox[0][1] != "000000" else "111111"
    for _ in range(auth.OTP_MAX_ATTEMPTS):
        assert not auth.verify_otp(token, wrong).ok
    assert "Too many" in auth.verify_otp(token, outbox[0][1]).message
    assert auth.get_account_role("alice") is None


def test_code_expires_after_five_minutes(outbox, clock):
    token = make().pending_token
    clock.advance(301)
    assert "expired" in auth.verify_otp(token, outbox[0][1]).message
    assert auth.get_account_role("alice") is None


def test_resend_cooldown_and_replacement(outbox, clock):
    token = make().pending_token
    assert "wait" in auth.resend_otp(token).message and len(outbox) == 1
    clock.advance(61)
    assert auth.resend_otp(token).ok and len(outbox) == 2
    if outbox[0][1] != outbox[1][1]:
        assert not auth.verify_otp(token, outbox[0][1]).ok
    assert auth.verify_otp(token, outbox[1][1]).ok


def test_resend_limit(outbox, clock):
    token = make().pending_token
    for _ in range(auth.OTP_MAX_RESENDS):
        clock.advance(61)
        assert auth.resend_otp(token).ok
    clock.advance(61)
    assert "limit" in auth.resend_otp(token).message


def test_cancel_and_retry_cannot_flood_an_inbox(outbox, clock):
    for _ in range(auth.MAX_CODE_EMAILS):
        auth.cancel_pending(make().pending_token)
    assert "Too many codes" in make().message and len(outbox) == auth.MAX_CODE_EMAILS
    clock.advance(auth.FAILURE_WINDOW_SECONDS + 1)
    assert make().ok


def test_abandoned_registration_is_released(outbox, clock):
    make()
    clock.advance(auth.PENDING_TTL_SECONDS + 1)
    assert make().ok


def test_sign_in_reopens_verification(outbox):
    make()
    assert auth.login("alice", "Wrong!Pass1").pending_token is None
    resumed = auth.login("alice", GOOD)
    assert resumed.account is None and resumed.pending_token
    assert auth.verify_otp(resumed.pending_token, outbox[0][1]).ok


def test_failed_email_creates_nothing(outbox, monkeypatch):
    monkeypatch.setattr(otp_email, "send_otp_email", lambda *a: False)
    result = make()
    assert not result.ok and "could not send" in result.message
    assert rows("SELECT * FROM pending_registrations") == [] and auth.get_account_role("alice") is None


def test_demo_mode_without_smtp():
    assert auth.registration_mode("Email") == "immediate"
    result = make()
    assert result.account and result.pending_token is None
    assert rows("SELECT verified FROM accounts") == [(0,)]


def test_strict_mode_blocks_unverifiable_signup(monkeypatch):
    monkeypatch.setattr(otp_email, "verification_required", lambda: True)
    assert not make().ok and not make(contact="9876543210", kind="Phone").ok
    assert auth.get_account_role("alice") is None


def test_smtp_failure_log_has_no_secrets(monkeypatch, caplog):
    values = {"SMTP_HOST": "smtp.invalid", "SMTP_USER": "u@example.com", "SMTP_PASSWORD": "s3cret-pw"}
    monkeypatch.setattr(otp_email, "setting", lambda name, default="": values.get(name, default))
    def boom(*a, **k):
        raise OSError("s3cret-pw 123456")
    monkeypatch.setattr(otp_email.smtplib, "SMTP", boom)
    assert otp_email.send_otp_email("a@example.com", "123456", 5) is False
    assert "123456" not in caplog.text and "s3cret" not in caplog.text


# ───────── migration and failures ─────────
def legacy_database():
    """The schema and hash format of the previous release."""
    con = sqlite3.connect(auth.DB_PATH)
    con.execute("""CREATE TABLE accounts (id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL, contact TEXT UNIQUE NOT NULL, contact_type TEXT NOT NULL,
        verified INTEGER NOT NULL DEFAULT 1, role TEXT NOT NULL DEFAULT 'NGO / Viewer',
        created_at TEXT DEFAULT CURRENT_TIMESTAMP)""")
    def old_hash(pw):
        return "abcd$" + hashlib.pbkdf2_hmac("sha256", pw.encode(), b"abcd", auth.LEGACY_ITERATIONS).hex()
    for name, contact, kind, role in [
        ("Old User", "Old@Example.com", "Email", "Government Officer"),   # space: invalid today, must still work
        ("dupe", "old@example.com", "Email", "Viewer"),
        ("phoney", "98765 43210", "Phone", "Administrator"),
    ]:
        con.execute("INSERT INTO accounts(username,password_hash,contact,contact_type,role) VALUES(?,?,?,?,?)",
                    (name, old_hash("password123"), contact, kind, role))
    con.commit()
    con.close()


def test_existing_database_is_migrated_in_place():
    legacy_database()
    assert auth.get_account_role("Old User") == "Government Officer"
    assert auth.get_account_role("phoney") == "Administrator"
    assert len(rows("SELECT 1 FROM accounts")) == 3
    assert auth.DB_PATH.with_name("accounts.pre-auth-upgrade.db").exists()
    assert "contact" in make("new1", "OLD@example.com").errors
    assert "contact" in make("new2", "+919876543210", "Phone").errors


def test_old_password_hash_is_upgraded_at_login():
    legacy_database()
    assert auth.login("Old User", "password123").ok
    assert rows("SELECT password_hash FROM accounts WHERE username='Old User'")[0][0].startswith("pbkdf2_sha256$")
    assert auth.login("Old User", "password123").ok


def test_database_failure_is_reported_cleanly():
    auth.DB_PATH.write_bytes(b"this is not a database" * 100)
    with pytest.raises(auth.AuthError) as error:
        auth.login("alice", GOOD)
    assert str(error.value) == auth.SERVICE_ERROR
