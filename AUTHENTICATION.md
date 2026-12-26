# Login and registration

## Run locally

Python 3.12 or 3.13. From the project folder:

```powershell
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
python -m streamlit run app.py
```

(`run_app.bat` does the same. On macOS/Linux activate with `source .venv/bin/activate`.)

**Keeping existing accounts:** stop the old app and copy its `data/vikas_drishti_accounts.db`
(and any `data/corporator_directory.csv`) into the new `data/` folder before the first run.

## Tests

```powershell
pip install -r requirements-dev.txt
python -m pytest
```

This also runs the three original script-style tests. Tests use temporary databases.

## Email verification

| Setup | Behaviour |
|---|---|
| SMTP not set (default) | **Demo mode**: account is active immediately; the screen says no email was sent |
| SMTP set, Email chosen | 6-digit code emailed; no account until it is entered |
| SMTP set, Phone chosen | Active immediately (there is no SMS sending) |
| `AUTH_REQUIRE_EMAIL_VERIFICATION="true"` | Only verified email registrations are accepted |

Set in `.streamlit/secrets.toml` (git-ignored) or environment variables:
`SMTP_HOST`, `SMTP_PORT` (587 STARTTLS, or 465 SSL), `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`.
The corporator notification feature uses the same names.

Code rules: valid 5 minutes, 5 attempts per code, resend after 60 seconds, 5 resends,
6 code emails per address per 15 minutes, unfinished registrations released after 30 minutes.
If the page is refreshed during verification, sign in with the new username and password to
return to the code screen.

## What changed

| File | Change |
|---|---|
| `backend/validation.py` (new) | Username, password, confirmation, email and phone rules |
| `backend/account_auth.py` | Rate limiting, stronger hashing, OTP flow, migration, error handling |
| `backend/otp_email.py` (new) | SMTP sending and settings |
| `auth_ui.py` (new) | Sign in, Create account and verification screens |
| `app.py` | Uses `auth_ui`; re-validates the session on every run; page guard; stable login layout |
| `assets/style.css` | Secondary button and full-height left panel |
| `requirements.txt` | Adds `phonenumbers`, `email-validator` (`pytest` is in `requirements-dev.txt`) |
| `.streamlit/secrets.toml.example` | SMTP and verification settings |
| `tests/` | New auth and UI tests. The permission script now uses a compliant password and a real session token |
| `backend/permissions.py` | Unchanged |

### Behaviour worth knowing

* **Password rules apply to new accounts only**, so demo and existing passwords still work.
* **Hashing:** PBKDF2-SHA256, now 600,000 iterations (was 180,000). Old hashes are upgraded at
  the next successful sign-in. An older copy of the app cannot read upgraded hashes.
* **Lockout:** 5 failures for a username (30 for one client address) within 15 minutes locks
  for 15 minutes.
* **Sessions:** 7 days; checked on every interaction; logout revokes the token on the server.
* **Database:** one column and three tables are added. Before that, a copy is saved as
  `data/vikas_drishti_accounts.pre-auth-upgrade.db`.
* **Usernames** are unique regardless of capitals for new accounts; sign-in stays case-sensitive.
* **Phone numbers** without a `+` country code are read as Indian and stored as `+91...`.
* **Password strength** updates when you press "Check password strength" or "Create account".

## Before a public deployment

* **Remove the demo accounts.** Their passwords, including Administrator, are public. They are
  recreated by `ensure_demo_accounts()`, so remove that call in `app.py`, the demo credentials
  panel, and the existing demo rows.
* Set up SMTP and `AUTH_REQUIRE_EMAIL_VERIFICATION="true"`.
* Serve over HTTPS. The session cookie is set from JavaScript, so it cannot be `HttpOnly`.
* The lockout also lets someone lock a known username for 15 minutes on purpose.
* Behind a shared proxy, many users may appear to have one client address.
* Registration says when a username, email or phone is already taken.
* SQLite needs persistent storage; on hosts with temporary disks, accounts are lost on restart.
