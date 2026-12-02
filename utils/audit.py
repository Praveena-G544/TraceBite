"""
utils/audit.py
--------------
Writes a line to the audit_logs table for important actions.

    from utils.audit import log_action

    log_action("CREATE", "customers", new_id, "Added customer Fresh Mart")

Pass db=db when you are inside `with transaction() as db:` so the log
line is saved together with the change (or rolled back with it).

Depends on: database/db.py, config.py
"""

from datetime import datetime

from flask import g

import config
from database.db import get_db


def log_action(action, table_name, record_id=None, details=None, db=None, system=False):
    if action not in config.AUDIT_ACTIONS:
        raise ValueError(f"Unknown audit action: {action}")
    user = None if system else g.get("user")      # system=True: automatic change, not a person
    (db or get_db()).execute(
        """INSERT INTO audit_logs (log_time, user_id, actor, action, table_name, record_id, details)
           VALUES (%s, %s, %s, %s, %s, %s, %s)""",
        (
            datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            user["user_id"] if user else None,
            user["username"] if user else "system",
            action,
            table_name,
            record_id,
            details,
        ),
    )


def describe_changes(old_row, new_values):
    """Readable 'field: old -> new' text for the audit log (only changed fields)."""
    parts = []
    for field, new in new_values.items():
        old = old_row[field]
        if (old if old is not None else "") != (new if new is not None else ""):
            parts.append(f"{field}: {old if old not in (None, '') else '-'} -> {new if new not in (None, '') else '-'}")
    return "; ".join(parts) if parts else "no field changed"
