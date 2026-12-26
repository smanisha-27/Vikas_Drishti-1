import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend import account_auth, otp_email  # noqa: E402


@pytest.fixture(autouse=True)
def isolated_accounts(tmp_path, monkeypatch):
    """Every test gets its own database, fast hashing and no SMTP settings."""
    monkeypatch.setattr(account_auth, "DB_PATH", tmp_path / "accounts.db")
    monkeypatch.setattr(account_auth, "PBKDF2_ITERATIONS", 1000)
    monkeypatch.setattr(account_auth, "LEGACY_ITERATIONS", 1000)
    monkeypatch.setattr(otp_email, "setting", lambda name, default="": default)


@pytest.fixture
def clock(monkeypatch):
    """Controllable time: call clock.advance(seconds)."""
    class Clock:
        now = 1_800_000_000.0
        def advance(self, seconds):
            self.now += seconds
    c = Clock()
    monkeypatch.setattr(account_auth, "_now", lambda: c.now)
    return c


@pytest.fixture
def outbox(monkeypatch):
    """Pretend SMTP is configured and capture codes instead of sending them."""
    sent = []
    monkeypatch.setattr(otp_email, "smtp_configured", lambda: True)
    monkeypatch.setattr(otp_email, "send_otp_email", lambda to, code, minutes: sent.append((to, code)) or True)
    return sent
