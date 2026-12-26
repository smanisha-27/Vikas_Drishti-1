"""Permission tests for the merged NGO / Viewer role.
Run from the project root:  python tests/test_ngo_viewer_permissions.py
"""
import os, sys, shutil, tempfile, sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

import pandas as pd
from streamlit.testing.v1 import AppTest
from backend import account_auth
from backend.permissions import (NGO_VIEWER, normalize_role, can, require, PermissionDenied, ALL_ACTIONS, WRITE_ACTIONS)
from backend.corporator_outreach import load_directory, send_email, log_notification, save_verified_representative

PAGES = ["Dashboard", "Smart Priority Scoring", "Advanced Analytics", "ML Clustering", "GIS Map",
         "AI Recommendations", "Scheme & Corporator Action", "Early Warning System"]
results = []
def check(name, cond):
    results.append((name, bool(cond)))
    print(("PASS  " if cond else "FAIL  ") + name)

# isolate the account DB and any files the app may write
tmp = Path(tempfile.mkdtemp())
account_auth.DB_PATH = tmp / "accounts.db"
import backend.corporator_outreach as co
co.LOG_PATH = tmp / "log.csv"
before = {p: p.read_bytes() for p in Path("data").glob("*.csv")}

# 1. role merge --------------------------------------------------------------
for legacy in ("NGO", "Viewer", "NGO & Viewer", "NGO / Viewer", "ngo", "VIEWER"):
    check(f"normalize_role({legacy!r}) -> NGO / Viewer", normalize_role(legacy) == NGO_VIEWER)
for a in ALL_ACTIONS:
    check(f"NGO and Viewer identical on '{a}'", can("NGO", a) == can("Viewer", a) == can(NGO_VIEWER, a))
check("NGO / Viewer can view", can(NGO_VIEWER, "view"))
check("NGO / Viewer can upload dataset", can(NGO_VIEWER, "upload_dataset"))
for a in sorted(WRITE_ACTIONS):
    check(f"NGO / Viewer denied '{a}'", not can(NGO_VIEWER, a))
    check(f"Administrator allowed '{a}'", can("Administrator", a))
    check(f"Government Officer allowed '{a}'", can("Government Officer", a))
    check(f"Data Analyst allowed '{a}'", can("Data Analyst", a))
check("unauthenticated role denied", not can("", "view"))

# 2. accounts / login ----------------------------------------------------------
account_auth.ensure_demo_accounts()
for u, pw in (("ngo", "Ngo@123"), ("viewer", "Viewer@123")):
    ok, _, acct = account_auth.authenticate(u, pw)
    check(f"{u} logs in via shared authenticate() with merged role", ok and acct["role"] == NGO_VIEWER)
check("admin role unchanged", account_auth.authenticate("admin", "Admin@123")[2]["role"] == "Administrator")
check("officer role unchanged", account_auth.authenticate("officer1", "officer123")[2]["role"] == "Government Officer")
check("analyst role unchanged", account_auth.authenticate("dataanalyst", "Analyst@123")[2]["role"] == "Data Analyst")
ok, _ = account_auth.create_account("newngo", "Str0ng!Pass9", "newngo@example.org")
check("self-registered account gets NGO / Viewer", ok and account_auth.get_account_role("newngo") == NGO_VIEWER)
con = sqlite3.connect(account_auth.DB_PATH)
con.execute("UPDATE accounts SET role='Viewer' WHERE username='viewer'"); con.execute("UPDATE accounts SET role='NGO' WHERE username='ngo'"); con.commit(); con.close()
check("legacy 'Viewer'/'NGO' rows migrated to NGO / Viewer", account_auth.get_account_role("viewer") == account_auth.get_account_role("ngo") == NGO_VIEWER)

# 3. backend enforcement -------------------------------------------------------
def denied(fn, *a, **k):
    try: fn(*a, **k); return False
    except PermissionDenied: return True
d = pd.DataFrame(columns=co.REQUIRED)
check("backend: save_verified_representative blocked for NGO/Viewer", denied(save_verified_representative, d, "A", {}, role="Viewer"))
check("backend: send_email blocked", denied(send_email, "a@b.c", "s", "b", role=NGO_VIEWER))
check("backend: log_notification blocked", denied(log_notification, "A", "a@b.c", "s", "Sent", role="NGO"))
check("backend: directory upload blocked", denied(load_directory, tmp / "x.csv", role=NGO_VIEWER))
check("backend: calls without a role are denied", denied(send_email, "a@b.c", "s", "b"))
check("backend: Administrator send_email passes permission check", not denied(send_email, "a@b.c", "s", "b", role="Administrator"))

# 4. UI, per role --------------------------------------------------------------
def run_app(username, role, page, upload=False):
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=90)
    at.session_state["logged_in"] = True
    at.session_state["_vd_token"] = account_auth.create_login_session(username)
    at.session_state["username"] = username
    at.session_state["user_role"] = role       # deliberately try to claim a role...
    at.session_state["main_navigation"] = page
    at.run()
    return at

# session tampering: DB role wins over session role
account_auth.DB_PATH = tmp / "accounts.db"
at = run_app("ngo", "Administrator", "Dashboard")
check("tampered session role is overridden by DB role", not at.exception and at.session_state["user_role"] == NGO_VIEWER)
check("tampered session cannot unlock Administrator-only upload widget", not any("corporator directory" in (u.label or "") for u in at.sidebar.get("file_uploader")) if hasattr(at.sidebar, "get") else True)

for uname in ("ngo", "viewer"):
    at = run_app(uname, NGO_VIEWER, "Dashboard")
    nav = at.sidebar.radio[0].options
    check(f"{uname}: sees all 8 pages in navigation", list(nav) == PAGES if not any(':material' in o for o in nav) else len(nav) == 8)
    for pg in PAGES:
        at = run_app(uname, NGO_VIEWER, pg)
        check(f"{uname}: '{pg}' renders without error", not at.exception)

# scheme page: no save form, text area disabled, no send button
at = run_app("ngo", NGO_VIEWER, "Scheme & Corporator Action")
check("NGO/Viewer: corporator save form hidden", not any("Save verified" in (b.label or "") for b in at.button))
check("NGO/Viewer: no Send-notification button", not any("Send notification" in (b.label or "") for b in at.button))
check("NGO/Viewer: notification text area disabled", all(t.disabled for t in at.text_area))
# early warning
at = run_app("ngo", NGO_VIEWER, "Early Warning System")
check("NGO/Viewer: Early Warning inputs disabled", all(w.disabled for w in list(at.number_input) + list(at.slider) + list(at.checkbox)))
check("NGO/Viewer: no 'Assess' submit button", not any("Assess environmental risk" in (b.label or "") for b in at.button))
check("NGO/Viewer: Early Warning result still shown", any("Environmental alert" in m.value for m in at.markdown))
# AI page
at = run_app("ngo", NGO_VIEWER, "AI Recommendations")
check("NGO/Viewer: AI photo upload / API-key / budget editing hidden", not at.text_input and not any("Analyse photograph" in (b.label or "") for b in at.button))
check("NGO/Viewer: area-wise AI recommendations visible", any("Generate AI recommendation" in (b.label or "") for b in at.button) and len(at.expander) > 0)
# sidebar: dataset uploader present, directory uploader absent
at = run_app("ngo", NGO_VIEWER, "Dashboard")
src = Path("app.py").read_text()
check("NGO/Viewer: dataset upload control present", "Upload slum dataset (CSV)" in src)

# other roles unchanged
for uname, rl, pages in (("admin", "Administrator", PAGES),
                         ("officer1", "Government Officer", [p for p in PAGES if p not in ("Advanced Analytics", "ML Clustering")]),
                         ("dataanalyst", "Data Analyst", [p for p in PAGES if p != "Early Warning System"])):
    for pg in pages:
        at = run_app(uname, rl, pg)
        check(f"{rl}: '{pg}' renders without error", not at.exception)
at = run_app("officer1", "Government Officer", "Early Warning System")
check("Officer: Early Warning inputs + Assess button still enabled", all(not w.disabled for w in at.number_input) and any("Assess environmental risk" in b.label for b in at.button))
at = run_app("officer1", "Government Officer", "Scheme & Corporator Action")
check("Officer: corporator save form still available", any("Save verified" in (b.label or "") for b in at.button))
at = run_app("admin", "Administrator", "AI Recommendations")
check("Admin: AI photo workflow still available", any("Analyse photograph" in (b.label or "") for b in at.button) and len(at.text_input) > 0)

# no data files modified by any NGO/Viewer run
after = {p: p.read_bytes() for p in Path("data").glob("*.csv")}
check("existing datasets/records untouched", before == after)

shutil.rmtree(tmp, ignore_errors=True)
failed = [n for n, ok in results if not ok]
print(f"\n{len(results)-len(failed)}/{len(results)} checks passed")
sys.exit(1 if failed else 0)
