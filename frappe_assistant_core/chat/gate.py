# Frappe Assistant Core - AI Assistant integration for Frappe Framework
# Copyright (C) 2025 Paul Clinton
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.

import frappe
from frappe import _


def is_chat_enabled() -> bool:
    """Return True when the FAC Chat module is enabled.

    Reads `Assistant Core Settings.enable_fac_chat`. Cached for the
    duration of the request via `frappe.local`.

    Fail-safe: if the field/doctype isn't available yet — e.g. mid-migration,
    when upgrading from a FAC build that predates `enable_fac_chat` — treat
    chat as OFF rather than raising. The transient result is NOT cached, so the
    real value is read once the schema is in place. This gate is a hot-path
    predicate (runs on every doc save via the wildcard dispatcher) and must
    never block a save or a migration.
    """
    cached = getattr(frappe.local, "_fac_chat_enabled", None)
    if cached is not None:
        return cached

    try:
        value = frappe.db.get_single_value("Assistant Core Settings", "enable_fac_chat")
    except Exception:
        # Field or DocType not present yet (migration in progress / older
        # schema). Off for now; don't cache so we re-read after migrate.
        return False

    enabled = bool(value)
    frappe.local._fac_chat_enabled = enabled
    return enabled


def can_enable_chat() -> bool:
    """Return True when the current user may enable FAC Chat and choose its users: Administrator only."""
    return frappe.session.user == "Administrator"


def is_chat_user(user: str | None = None) -> bool:
    """Return True for Administrator and the users listed in FAC Chat Users on Assistant Core Settings."""
    user = user or frappe.session.user
    return user == "Administrator" or bool(
        frappe.db.exists("FAC Chat User", {"parenttype": "Assistant Core Settings", "user": user})
    )


def throw_contact_administrator() -> None:
    frappe.throw(
        _(
            "Only Administrator can enable FAC Chat and choose who can use it. Please contact Administrator to enable it."
        ),
        frappe.PermissionError,
        title=_("Contact Administrator"),
    )


def clear_chat_gate_cache() -> None:
    """Drop the per-request cache. Call after toggling the gate."""
    if hasattr(frappe.local, "_fac_chat_enabled"):
        delattr(frappe.local, "_fac_chat_enabled")
