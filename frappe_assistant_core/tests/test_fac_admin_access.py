# Frappe Assistant Core - AI Assistant integration for Frappe Framework
# Copyright (C) 2025 Paul Clinton
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.

"""FAC Admin is only for System Managers and Assistant Admins.

Frappe sends a user with one app on the apps screen straight to it after login, so an entry
shown to everyone made FAC Admin every user's home page.
"""

from unittest.mock import patch

import frappe
from frappe.apps import get_apps
from frappe.desk.desk_page import get as open_page

from frappe_assistant_core.api.admin.server import get_server_settings
from frappe_assistant_core.tests.base_test import BaseAssistantTest
from frappe_assistant_core.utils.cache import get_cached_server_settings

APP = "frappe_assistant_core"
PAGE = "fac-admin"
ADMIN_ROLES = ("System Manager", "Assistant Admin")


class TestFacAdminAccess(BaseAssistantTest):
    def _apps_of(self, role: str) -> list[str]:
        with self.set_user(self.make_throwaway_user("fac-admin-access", (role,))):
            return [app["name"] for app in get_apps()]

    def test_apps_screen_hides_fac_from_other_users(self):
        self.assertNotIn(APP, self._apps_of("Assistant User"))

    def test_apps_screen_shows_fac_to_admins(self):
        for role in ADMIN_ROLES:
            with self.subTest(role=role):
                self.assertIn(APP, self._apps_of(role))

    def test_other_users_cannot_open_the_page(self):
        with self.set_user(self.make_throwaway_user("fac-admin-access", ("Assistant User",))):
            self.assertRaises(frappe.PermissionError, open_page, PAGE)

    def test_admins_can_open_the_page(self):
        for role in ADMIN_ROLES:
            with (
                self.subTest(role=role),
                self.set_user(self.make_throwaway_user("fac-admin-access", (role,))),
            ):
                self.assertTrue(open_page(PAGE))

    def test_the_page_gets_the_saved_settings(self):
        """Not the cached copy, which saving the form leaves behind for up to 30 minutes."""
        self.addCleanup(get_cached_server_settings.clear_cache)
        get_cached_server_settings.clear_cache()
        get_cached_server_settings()  # Production: the chat page and a scheduled job fill it.
        settings = frappe.get_single("Assistant Core Settings")
        settings.server_enabled = 0 if settings.server_enabled else 1
        settings.save()

        shown = get_server_settings()

        self.assertEqual(shown["server_enabled"], settings.server_enabled)
        self.assertEqual(shown["mcp_endpoint_url"], settings.mcp_endpoint_url)

    def test_the_page_shows_the_current_domain(self):
        """The URL is saved at install, before the site gets its own domain."""
        path = "/api/method/frappe_assistant_core.api.fac_endpoint.handle_mcp"
        frappe.db.set_single_value(
            "Assistant Core Settings", "mcp_endpoint_url", f"http://old.example.com{path}"
        )

        with patch.dict(frappe.local.conf, {"host_name": "https://new.example.com:8443"}):
            shown = get_server_settings()

        self.assertEqual(shown["mcp_endpoint_url"], f"https://new.example.com:8443{path}")
