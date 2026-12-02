"""
utils/validators.py
-------------------
Checks form / JSON input before it goes near the database.

Typical use inside a route:

    v = Validator(request.form)
    name  = v.text("customer_name", "Customer name", max_len=120)
    phone = v.phone("contact_number", "Contact number")
    email = v.email("email", "Email", required=False)
    if not v.ok:
        flash(v.message(), "danger")      # or return api_error(...)
    else:
        ...insert using name, phone, email...

Every method returns the CLEANED value (trimmed text, real numbers,
ISO dates). If the value is bad it records an error and returns None.
"""

import math
import re
from datetime import datetime

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
IDENT_RE = re.compile(r"^[a-z_]+$")


class Validator:
    def __init__(self, data):
        self.data = data          # request.form, request.get_json() dict, ...
        self.errors = {}          # field name -> message

    # -- helpers ------------------------------------------------------
    @property
    def ok(self):
        return not self.errors

    def message(self):
        """All errors as one readable sentence for flash messages."""
        return " ".join(self.errors.values())

    def _raw(self, field):
        value = self.data.get(field)
        if isinstance(value, str):
            value = value.strip()
        return None if value in ("", None) else value

    def add_error(self, field, message):
        """Record your own error, e.g. a duplicate-name check done in the route."""
        self.errors.setdefault(field, message)

    def _fail(self, field, message):
        self.errors.setdefault(field, message)
        return None

    # -- text ---------------------------------------------------------
    def text(self, field, label, required=True, max_len=255, min_len=1):
        value = self._raw(field)
        if value is None:
            return self._fail(field, f"{label} is required.") if required else None
        value = str(value)
        if len(value) < min_len:
            return self._fail(field, f"{label} must be at least {min_len} characters.")
        if len(value) > max_len:
            return self._fail(field, f"{label} must be at most {max_len} characters.")
        return value

    def email(self, field, label="Email", required=False):
        value = self._raw(field)
        if value is None:
            return self._fail(field, f"{label} is required.") if required else None
        value = str(value).lower()
        if len(value) > 254 or not EMAIL_RE.match(value):
            return self._fail(field, f"{label} is not a valid email address.")
        return value

    def phone(self, field, label="Contact number", required=True):
        value = self._raw(field)
        if value is None:
            return self._fail(field, f"{label} is required.") if required else None
        value = str(value)
        digits = re.sub(r"\D", "", value)
        if not re.fullmatch(r"[0-9+\-()\s]+", value) or not 7 <= len(digits) <= 15:
            return self._fail(field, f"{label} must contain 7 to 15 digits (only digits, spaces, + - ( ) allowed).")
        return value

    # -- numbers ------------------------------------------------------
    def integer(self, field, label, required=True, min_value=None, max_value=None):
        value = self._raw(field)
        if value is None:
            return self._fail(field, f"{label} is required.") if required else None
        try:
            number = int(str(value))
        except ValueError:
            return self._fail(field, f"{label} must be a whole number.")
        return self._range(field, label, number, min_value, max_value)

    def number(self, field, label, required=True, min_value=0, max_value=None, positive=False):
        """Decimal number. positive=True means it must be greater than zero.
        By default negative numbers are rejected (min_value=0)."""
        value = self._raw(field)
        if value is None:
            return self._fail(field, f"{label} is required.") if required else None
        try:
            number = float(str(value))
        except ValueError:
            return self._fail(field, f"{label} must be a number.")
        if not math.isfinite(number):
            return self._fail(field, f"{label} must be a valid number.")
        if positive and number <= 0:
            return self._fail(field, f"{label} must be greater than zero.")
        return self._range(field, label, number, min_value, max_value)

    def _range(self, field, label, number, min_value, max_value):
        if min_value is not None and number < min_value:
            return self._fail(field, f"{label} cannot be less than {min_value}.")
        if max_value is not None and number > max_value:
            return self._fail(field, f"{label} cannot be more than {max_value}.")
        return number

    # -- dates --------------------------------------------------------
    def date(self, field, label, required=True, not_before=None, not_after=None):
        """Returns 'YYYY-MM-DD'. not_before/not_after are 'YYYY-MM-DD' strings."""
        value = self._raw(field)
        if value is None:
            return self._fail(field, f"{label} is required.") if required else None
        try:
            parsed = datetime.strptime(str(value), "%Y-%m-%d")
        except ValueError:
            return self._fail(field, f"{label} is not a valid date (use YYYY-MM-DD).")
        if not 2000 <= parsed.year <= 2100:
            return self._fail(field, f"{label} must be between the years 2000 and 2100.")
        iso = parsed.strftime("%Y-%m-%d")
        if not_before and iso < not_before:
            return self._fail(field, f"{label} cannot be before {not_before}.")
        if not_after and iso > not_after:
            return self._fail(field, f"{label} cannot be after {not_after}.")
        return iso

    # -- fixed lists and database ids ---------------------------------
    def choice(self, field, label, choices, required=True):
        value = self._raw(field)
        if value is None:
            return self._fail(field, f"{label} is required.") if required else None
        if value not in choices:
            return self._fail(field, f"{label} must be one of: {', '.join(choices)}.")
        return value

    def record_id(self, field, label, db, table, id_column, required=True):
        """Checks that the chosen id really exists (foreign key validation).
        table / id_column come from YOUR code, never from the user."""
        number = self.integer(field, label, required=required, min_value=1)
        if number is None:
            return None
        if not (IDENT_RE.match(table) and IDENT_RE.match(id_column)):
            raise ValueError("Invalid table or column name")
        found = db.execute(f"SELECT 1 FROM {table} WHERE {id_column} = %s", (number,)).fetchone()
        if not found:
            return self._fail(field, f"The selected {label.lower()} does not exist.")
        return number
