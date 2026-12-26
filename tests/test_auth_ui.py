"""End-to-end tests of the real app.py with Streamlit's AppTest."""
import pytest
from streamlit.testing.v1 import AppTest

from backend import account_auth as auth
from backend.permissions import NGO_VIEWER
from conftest import ROOT

GOOD = "Str0ng!Pass9"


def app(**state):
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=90)
    at.session_state["intro_done"] = True
    for key, value in state.items():
        at.session_state[key] = value
    return at.run()


def text(at, key):
    return at.text_input(key=key)


def shown(at):
    return " ".join(m.value for m in list(at.markdown) + list(at.error))


def sign_in(at, username, password):
    text(at, "login_username").input(username)
    text(at, "login_password").input(password)
    next(b for b in at.button if b.label == "Sign in").click().run()
    return at


def fill_signup(at, username="alice", password=GOOD, confirm=GOOD, email="alice@example.com"):
    text(at, "signup_username").input(username)
    text(at, "signup_password").input(password)
    text(at, "signup_confirm_password").input(confirm)
    text(at, "signup_email").input(email)
    next(b for b in at.button if b.label == "Create account").click().run()
    return at


def signed_out(at):
    assert not at.exception
    return not at.session_state["logged_in"] and len(at.sidebar.radio) == 0


def test_empty_submit_shows_inline_errors():
    at = sign_in(app(), "", "")
    assert signed_out(at) and "Enter your username." in shown(at) and "Enter your password." in shown(at)


def test_bad_credentials_show_generic_error():
    at = sign_in(app(), "admin", "nope")
    assert signed_out(at) and auth.BAD_CREDENTIALS in shown(at)
    assert at.session_state["login_password"] == ""


@pytest.mark.parametrize("user,password,role,pages", [
    ("admin", "Admin@123", "Administrator", 8), ("officer1", "officer123", "Government Officer", 6),
    ("dataanalyst", "Analyst@123", "Data Analyst", 7), ("ngo", "Ngo@123", NGO_VIEWER, 8),
])
def test_each_role_reaches_its_dashboard(user, password, role, pages):
    at = sign_in(app(), user, password)
    assert not at.exception and at.session_state["user_role"] == role
    assert len(at.sidebar.radio[0].options) == pages
    assert password not in [at.session_state[k] for k in ("login_password",) if k in at.session_state]
    assert auth.username_for_session(at.session_state["_vd_token"]) == user


def test_registration_errors_keep_entries():
    at = fill_signup(app(), username="a b", password="weak", confirm="other", email="bad")
    assert signed_out(at)
    for message in ("Spaces are not allowed", "at least 8", "do not match", "valid email"):
        assert message in shown(at)
    assert at.session_state["signup_username"] == "a b"


def test_registration_signs_in_as_restricted_viewer_and_drops_passwords():
    at = fill_signup(app())
    assert not at.exception and at.session_state["user_role"] == NGO_VIEWER
    assert not any("corporator directory" in (u.label or "") for u in at.get("file_uploader"))
    for key in ("signup_password", "signup_confirm_password"):
        assert key not in at.session_state or at.session_state[key] == ""


def test_otp_screen_activates_account(outbox):
    at = fill_signup(app())
    assert signed_out(at) and auth.get_account_role("alice") is None
    wrong = "000000" if outbox[0][1] != "000000" else "111111"
    text(at, "signup_otp").input(wrong)
    next(b for b in at.button if b.label == "Verify and activate").click().run()
    assert signed_out(at) and "Incorrect code" in shown(at) and outbox[0][1] not in shown(at)
    text(at, "signup_otp").input(outbox[0][1])
    next(b for b in at.button if b.label == "Verify and activate").click().run()
    assert at.session_state["logged_in"] and auth.get_account_role("alice") == NGO_VIEWER


def test_unauthenticated_visitor_sees_no_protected_page():
    at = app(main_navigation="Early Warning System")
    assert signed_out(at)


@pytest.mark.parametrize("state", [
    {"logged_in": True, "username": "admin", "user_role": "Administrator"},                      # no token
    {"logged_in": True, "username": "admin", "user_role": "Administrator", "_vd_token": "x" * 43},  # forged
])
def test_fabricated_session_is_rejected(state):
    auth.ensure_demo_accounts()
    assert signed_out(app(**state))


def test_token_cannot_be_used_for_another_user():
    auth.ensure_demo_accounts()
    token = auth.create_login_session("ngo")
    assert signed_out(app(logged_in=True, username="admin", user_role="Administrator", _vd_token=token))


def test_role_is_reread_from_database():
    auth.ensure_demo_accounts()
    at = app(logged_in=True, username="ngo", user_role="Administrator", _vd_token=auth.create_login_session("ngo"))
    assert at.session_state["user_role"] == NGO_VIEWER


def test_page_outside_role_is_not_opened():
    auth.ensure_demo_accounts()
    at = app(logged_in=True, username="officer1", _vd_token=auth.create_login_session("officer1"),
             main_navigation="ML Clustering")
    assert not at.exception and at.sidebar.radio[0].value == "Dashboard"


def test_logout_invalidates_the_session():
    at = sign_in(app(), "admin", "Admin@123")
    token = at.session_state["_vd_token"]
    next(b for b in at.button if b.label == "Logout").click().run()
    assert signed_out(at) and auth.username_for_session(token) is None
    assert signed_out(app(logged_in=True, username="admin", _vd_token=token))


def test_expired_session_is_signed_out_on_next_run(clock):
    at = sign_in(app(), "admin", "Admin@123")
    clock.advance(auth.SESSION_TTL_SECONDS + 1)
    at.run()
    assert signed_out(at)


def test_refresh_restores_session_from_cookie(monkeypatch):
    import streamlit as st
    auth.ensure_demo_accounts()
    token = auth.create_login_session("officer1")
    monkeypatch.setattr(type(st.context), "cookies", property(lambda self: {"vd_session": token}))
    at = app()
    assert at.session_state["logged_in"] and at.session_state["username"] == "officer1"
    auth.delete_login_session(token)
    assert signed_out(app())
