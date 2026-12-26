"""Sign in, Create account and email verification forms.

Work happens in button callbacks, which lets password fields be cleared from
session state as soon as they have been used.
"""
from __future__ import annotations

import streamlit as st

from backend import account_auth as auth
from backend.permissions import normalize_role
from backend.validation import PASSWORD_MAX, USERNAME_MAX, password_rules, password_strength

_REQUIRED = " :red[*]"
_PASSWORD_KEYS = ("login_password", "signup_password", "signup_confirm_password")


def _client_id():
    try:
        address = st.context.ip_address   # None on localhost
        return address if isinstance(address, str) else None
    except Exception:
        return None


def _clear_passwords(*keys):
    for key in keys or _PASSWORD_KEYS:
        st.session_state[key] = ""


def _sign_in(account, message):
    """Start an authenticated session for an account that has just proved itself."""
    token = auth.create_login_session(account["username"])
    _clear_passwords()
    for key in ("vd_pending", "vd_login_result", "vd_signup_result", "vd_otp_result", "main_navigation"):
        st.session_state.pop(key, None)
    st.session_state.update({
        "logged_in": True,
        "username": account["username"],
        "user_role": normalize_role(account["role"]),
        "_vd_token": token,
        "_vd_cookie_pending": token,
        "_vd_flash": message,
    })


def _guard(result_key, action):
    """Run a callback, turning database failures into a friendly message."""
    try:
        action()
    except auth.AuthError:
        st.session_state[result_key] = auth.Result(False, auth.SERVICE_ERROR)


# ───────────── callbacks ─────────────
def _on_login():
    def action():
        result = auth.login(st.session_state.get("login_username"), st.session_state.get("login_password"), _client_id())
        _clear_passwords("login_password")
        if result.account:
            _sign_in(result.account, result.message)
        elif result.pending_token:
            st.session_state["vd_pending"] = result.pending_token
            st.session_state["vd_otp_result"] = result
        else:
            st.session_state["vd_login_result"] = result
    _guard("vd_login_result", action)


def _on_register():
    def action():
        kind = st.session_state.get("signup_contact_type", "Email")
        result = auth.register(
            st.session_state.get("signup_username"), st.session_state.get("signup_password"),
            st.session_state.get("signup_confirm_password"),
            st.session_state.get("signup_phone" if kind == "Phone" else "signup_email"), kind)
        if result.account:
            _sign_in(result.account, result.message + " You are now signed in.")
        elif result.pending_token:
            _clear_passwords()
            st.session_state.pop("vd_signup_result", None)
            st.session_state["vd_pending"] = result.pending_token
            st.session_state["vd_otp_result"] = result
        else:
            st.session_state["vd_signup_result"] = result     # keep entries so they can be fixed
    _guard("vd_signup_result", action)


def _on_verify():
    def action():
        result = auth.verify_otp(st.session_state.get("vd_pending"), st.session_state.get("signup_otp"))
        st.session_state["signup_otp"] = ""
        if result.account:
            _sign_in(result.account, result.message)
        elif result.pending_token:
            st.session_state["vd_otp_result"] = result
        else:
            st.session_state.pop("vd_pending", None)
            st.session_state["vd_signup_result"] = result
    _guard("vd_otp_result", action)


def _on_resend():
    def action():
        result = auth.resend_otp(st.session_state.get("vd_pending"))
        if result.pending_token:
            st.session_state["vd_otp_result"] = result
        else:
            st.session_state.pop("vd_pending", None)
            st.session_state["vd_signup_result"] = result
    _guard("vd_otp_result", action)


def _on_cancel():
    def action():
        auth.cancel_pending(st.session_state.pop("vd_pending", None))
        st.session_state.pop("vd_otp_result", None)
    _guard("vd_otp_result", action)


# ───────────── widgets ─────────────
def _forget_contact_error():
    result = st.session_state.get("vd_signup_result")
    if result:
        result.errors.pop("contact", None)
        if not result.errors:
            st.session_state.pop("vd_signup_result", None)


def _errors(result_key):
    result = st.session_state.get(result_key)
    return result.errors if result else {}


def _inline(result_key, name):
    # The slot is always created: if elements appeared and disappeared between fields,
    # the inputs below would shift and Streamlit could lose what was typed in them.
    slot = st.empty()
    message = _errors(result_key).get(name)
    if message:
        slot.markdown(f":red[:material/error: {message}]")


def _banner(result_key):
    slot = st.empty()
    result = st.session_state.get(result_key)
    if result and result.message:
        (slot.success if result.ok else slot.error)(result.message)


def _strength_meter():
    password = st.session_state.get("signup_password", "")
    username = st.session_state.get("signup_username", "")
    if not password:
        st.caption("Use 8 or more characters with upper and lower case letters, a digit and a special character. "
                   "Select \"Check password strength\" to test yours.")
        return
    percent, label = password_strength(password, username)
    st.progress(percent, text=f"Password strength: {label}")
    missing = [rule for rule, ok in password_rules(password, username) if not ok]
    if missing:
        st.caption("Still needed: " + "; ".join(missing))


def _login_form():
    with st.form("signin_form", clear_on_submit=False):
        st.text_input("Username" + _REQUIRED, key="login_username", placeholder="Enter your username",
                      autocomplete="username")
        _inline("vd_login_result", "username")
        st.text_input("Password" + _REQUIRED, type="password", key="login_password", placeholder="Enter your password",
                      autocomplete="current-password")
        _inline("vd_login_result", "password")
        st.form_submit_button("Sign in", type="primary", width="stretch", on_click=_on_login)
    result = st.session_state.get("vd_login_result")
    if result and not result.errors:
        _banner("vd_login_result")


def _signup_form():
    # The contact type sits outside the form so the field below it changes at once.
    kind = st.radio("Contact type" + _REQUIRED, ["Email", "Phone"], horizontal=True, key="signup_contact_type",
                    on_change=_forget_contact_error)
    # A form sends every typed value when a button is pressed. Loose inputs do not:
    # tabbing through the show/hide password button can leave a password unsent.
    with st.form("signup_form", clear_on_submit=False):
        st.text_input("Choose username" + _REQUIRED, key="signup_username", max_chars=USERNAME_MAX + 2,
                      placeholder="3–30 letters, numbers, _ or -")
        _inline("vd_signup_result", "username")
        st.text_input("Create password" + _REQUIRED, type="password", key="signup_password",
                      max_chars=PASSWORD_MAX + 1, placeholder="At least 8 characters", autocomplete="new-password")
        _inline("vd_signup_result", "password")
        with st.container():       # one fixed slot, whatever the meter shows
            _strength_meter()
        st.text_input("Confirm password" + _REQUIRED, type="password", key="signup_confirm_password",
                      max_chars=PASSWORD_MAX + 1, placeholder="Type the same password again",
                      autocomplete="new-password")
        _inline("vd_signup_result", "confirm")
        if kind == "Email":
            st.text_input("Email address" + _REQUIRED, key="signup_email", placeholder="name@example.com",
                          autocomplete="email")
        else:
            st.text_input("Phone number" + _REQUIRED, key="signup_phone",
                          placeholder="9876543210 or +14155552671", autocomplete="tel")
        _inline("vd_signup_result", "contact")
        # The first button is the one the Enter key presses.
        st.form_submit_button("Create account", type="primary", width="stretch", on_click=_on_register)
        st.form_submit_button("Check password strength", width="stretch")
    _banner("vd_signup_result")

    mode = auth.registration_mode(kind)
    if mode == "otp":
        st.caption("We will email you a 6-digit code. Your account is activated after you enter it.")
    elif mode == "blocked":
        st.warning("Email verification is required here, so this option cannot create an account.")
    elif kind == "Phone":
        st.caption("Phone numbers are not verified (no SMS is sent). The account is activated immediately.")
    else:
        st.caption(":material/science: **Development / demo mode:** email (SMTP) is not configured, so no email is "
                   "sent and the account is activated immediately.")
    st.caption("Self-registered accounts receive the NGO / Viewer role (view-only access plus dataset upload).")


def _verification_screen():
    st.markdown("#### Verify your email")
    _banner("vd_otp_result")
    with st.form("otp_form"):
        st.text_input("Verification code" + _REQUIRED, key="signup_otp", max_chars=6, placeholder="6-digit code",
                      autocomplete="one-time-code")
        st.form_submit_button("Verify and activate", type="primary", width="stretch", on_click=_on_verify)
    left, right = st.columns(2)
    left.button("Resend code", width="stretch", on_click=_on_resend, key="otp_resend")
    right.button("Cancel", width="stretch", on_click=_on_cancel, key="otp_cancel")
    st.caption(f"The code is valid for {auth.OTP_TTL_SECONDS // 60} minutes. You can request a new one "
               f"after {auth.OTP_RESEND_COOLDOWN_SECONDS} seconds.")


def render_auth_forms():
    if st.session_state.get("vd_pending"):
        _verification_screen()
        return
    tab_login, tab_signup = st.tabs(["Sign in", "Create account"])
    with tab_login:
        _login_form()
    with tab_signup:
        _signup_form()
