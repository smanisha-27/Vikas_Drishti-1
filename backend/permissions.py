"""Central role/permission rules for Vikas Drishti.

NGO and Viewer are ONE merged role, displayed everywhere as ``NGO / Viewer``.
Its permission level is:  view-only access to every feature  +  dataset upload.

Administrator, Government Officer, Data Analyst (and any other existing role)
keep exactly the capabilities they had before; this module does not restrict them.

Every backend function that writes, sends, saves or changes something calls
``require(role, action)`` so the restriction holds even if a UI control is
shown, re-enabled or bypassed.
"""
from __future__ import annotations

NGO_VIEWER = "NGO / Viewer"

# Every historical spelling of the two roles maps onto the single merged role.
_NGO_VIEWER_ALIASES = {"ngo", "viewer", "ngo & viewer", "ngo / viewer", "ngo/viewer", "ngo and viewer"}

# The ONLY actions NGO / Viewer may perform. Anything else is denied.
NGO_VIEWER_ALLOWED = frozenset({"view", "upload_dataset"})

# Known write / input / admin actions (documentation + typo protection).
WRITE_ACTIONS = frozenset({
    "upload_corporator_directory",   # replace the trusted directory
    "save_corporator",               # add/modify directory records
    "send_notification",             # email / notification log writes
    "edit_notification_draft",
    "run_early_warning_assessment",  # custom inputs into Early Warning
    "ai_photo_workflow",             # photo upload, API key, budget edits, AI image generation
    "edit_ai_settings",
    "edit_budget",
    "admin_operation",
})
ALL_ACTIONS = NGO_VIEWER_ALLOWED | WRITE_ACTIONS


class PermissionDenied(PermissionError):
    """Raised when a role attempts an action it is not permitted to perform."""


def normalize_role(role) -> str:
    """Return the canonical role name (merging NGO and Viewer)."""
    text = (role or "").strip()
    return NGO_VIEWER if text.lower() in _NGO_VIEWER_ALIASES else text


def is_ngo_viewer(role) -> bool:
    return normalize_role(role) == NGO_VIEWER


def can(role, action: str) -> bool:
    if action not in ALL_ACTIONS:
        return False  # unknown action: deny
    role = normalize_role(role)
    if not role:
        return False  # no authenticated role: deny
    if role == NGO_VIEWER:
        return action in NGO_VIEWER_ALLOWED
    return True  # Administrator, Government Officer, Data Analyst, ...: unchanged


def require(role, action: str) -> None:
    if not can(role, action):
        raise PermissionDenied(
            f"The '{normalize_role(role) or 'unauthenticated'}' role is not permitted to perform '{action}'. "
            "NGO / Viewer access is limited to viewing results and uploading datasets."
        )
