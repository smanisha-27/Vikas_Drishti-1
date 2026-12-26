"""Pure input-validation rules for sign in and registration (no database, no UI).

Every function returns an error message string, or None / a normalised value.
"""
from __future__ import annotations

import re

import phonenumbers
from email_validator import EmailNotValidError, validate_email

USERNAME_MIN, USERNAME_MAX = 3, 30
PASSWORD_MIN, PASSWORD_MAX = 8, 128
DEFAULT_PHONE_REGION = "IN"   # numbers typed without a "+country code" are read as Indian

_USERNAME_RE = re.compile(r"[A-Za-z0-9_-]+")
_PHONE_CHARS_RE = re.compile(r"\+?[0-9\s().-]+")


def clean_username(username) -> str:
    """Strip accidental leading/trailing spaces. Passwords are never passed through this."""
    return (username or "").strip()


def validate_username(username) -> str | None:
    """Rules for NEW usernames. Sign in deliberately does not apply them, so that
    older accounts created under looser rules keep working."""
    name = clean_username(username)
    if not name:
        return "Username is required."
    if len(name) < USERNAME_MIN:
        return f"Username must be at least {USERNAME_MIN} characters."
    if len(name) > USERNAME_MAX:
        return f"Username must be at most {USERNAME_MAX} characters."
    if not _USERNAME_RE.fullmatch(name):
        return "Use only letters, numbers, underscores (_) and hyphens (-). Spaces are not allowed."
    return None


def password_rules(password, username="") -> list[tuple[str, bool]]:
    """(rule description, satisfied?) pairs, used by both validation and the strength meter."""
    pw = password or ""
    name = clean_username(username).casefold()
    return [
        (f"{PASSWORD_MIN} to {PASSWORD_MAX} characters", PASSWORD_MIN <= len(pw) <= PASSWORD_MAX),
        ("An uppercase letter", any(c.isupper() for c in pw)),
        ("A lowercase letter", any(c.islower() for c in pw)),
        ("A digit", any(c.isdigit() for c in pw)),
        ("A special character", any(not c.isalnum() and not c.isspace() for c in pw)),
        ("Does not contain your username", bool(pw) and (not name or name not in pw.casefold())),
    ]


def validate_password(password, username="") -> str | None:
    pw = password or ""
    if not pw:
        return "Password is required."
    if len(pw) < PASSWORD_MIN:
        return f"Password must be at least {PASSWORD_MIN} characters."
    if len(pw) > PASSWORD_MAX:
        return f"Password must be at most {PASSWORD_MAX} characters."
    missing = [label.split(" ", 1)[1] for label, ok in password_rules(pw, username)[1:5] if not ok]
    if missing:
        return "Password needs at least one " + ", one ".join(missing) + "."
    if not password_rules(pw, username)[5][1]:
        return "Password must not contain your username."
    return None


def validate_confirmation(password, confirm) -> str | None:
    if not confirm:
        return "Please confirm your password."
    if password != confirm:
        return "Passwords do not match."
    return None


def password_strength(password, username="") -> tuple[int, str]:
    """(percentage 0-100, label). "Strong" is only shown when every rule passes."""
    pw = password or ""
    if not pw:
        return 0, "Not entered"
    rules = password_rules(pw, username)
    passed = sum(ok for _, ok in rules)
    if passed == len(rules):
        return (100, "Very strong") if len(pw) >= 12 else (85, "Strong")
    percent = int(passed / len(rules) * 70)
    return percent, "Fair" if passed >= 4 else "Weak"


def normalize_email(value) -> tuple[str | None, str | None]:
    """Return (normalised address, None) or (None, error). Addresses are compared
    case-insensitively, so the whole address is lower-cased."""
    text = (value or "").strip()
    if not text:
        return None, "Email address is required."
    try:
        result = validate_email(text, check_deliverability=False)
    except EmailNotValidError:
        return None, "Enter a valid email address, such as name@example.com."
    return result.normalized.lower(), None


def normalize_phone(value) -> tuple[str | None, str | None]:
    """Return (E.164 number such as +919876543210, None) or (None, error)."""
    text = (value or "").strip()
    if not text:
        return None, "Phone number is required."
    invalid = "Enter a valid phone number, such as 9876543210 or +14155552671."
    if len(text) > 30 or not _PHONE_CHARS_RE.fullmatch(text):
        return None, invalid
    try:
        number = phonenumbers.parse(text, DEFAULT_PHONE_REGION)
    except phonenumbers.NumberParseException:
        return None, invalid
    if not phonenumbers.is_valid_number(number):
        return None, invalid
    return phonenumbers.format_number(number, phonenumbers.PhoneNumberFormat.E164), None


def normalize_contact(value, contact_type) -> tuple[str | None, str | None]:
    return normalize_phone(value) if contact_type == "Phone" else normalize_email(value)
