# Frappe Assistant Core - AI Assistant integration for Frappe Framework
# Copyright (C) 2025 Paul Clinton
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.

"""Only Administrator enables FAC Chat and picks who gets it (Assistant Core Settings)."""

from contextlib import contextmanager
from unittest.mock import Mock, patch

import frappe
from frappe.utils import set_request
from frappe.website.serve import get_response

from frappe_assistant_core.chat.api import discovery
from frappe_assistant_core.chat.api.settings.access import _is_faco_member, can_use_faco
from frappe_assistant_core.chat.gate import clear_chat_gate_cache
from frappe_assistant_core.tests.base_test import BaseAssistantTest
from frappe_assistant_core.www import copilot

SETTINGS = "Assistant Core Settings"
TEST_USER = "fac-chat-switch-test@example.com"


@contextmanager
def _as_system_manager():
    frappe.set_user(TEST_USER)  # nosemgrep: frappe-setuser — act as a non-Administrator
    clear_chat_gate_cache()
    try:
        with patch("frappe.get_roles", autospec=True, return_value=["All", "System Manager"]):
            yield
    finally:
        frappe.set_user("Administrator")  # nosemgrep: frappe-setuser


def _stored():
    return frappe.db.get_single_value(SETTINGS, "enable_fac_chat", cache=False)


class TestChatAdministratorOnly(BaseAssistantTest):
    def setUp(self):
        super().setUp()
        frappe.set_user("Administrator")  # nosemgrep: frappe-setuser
        if not frappe.db.exists("User", TEST_USER):
            frappe.get_doc(
                {"doctype": "User", "email": TEST_USER, "first_name": "Chat", "send_welcome_email": 0}
            ).insert(ignore_permissions=True)
        self._pick()
        self._store(0)
        # The real sync commits through PluginPersistence, so the switch would outlive the test.
        sync = patch.object(discovery, "_sync_faco_plugin_state", autospec=True, return_value="unchanged")
        sync.start()
        self.addCleanup(sync.stop)
        self.addCleanup(clear_chat_gate_cache)

    def _store(self, value):
        # Production: 0 is the install default; 1 is a site where chat was switched on earlier.
        frappe.db.set_single_value(SETTINGS, "enable_fac_chat", value)
        frappe.clear_document_cache(SETTINGS, SETTINGS)
        clear_chat_gate_cache()

    def _pick(self, *users):
        settings = frappe.get_single(SETTINGS)
        settings.set("fac_chat_users", [{"user": user} for user in users])
        settings.save()

    def test_system_manager_cannot_enable_from_the_settings_form(self):
        with _as_system_manager():
            settings = frappe.get_single(SETTINGS)
            settings.enable_fac_chat = 1
            with self.assertRaisesRegex(frappe.PermissionError, "contact Administrator"):
                settings.save()
        self.assertEqual(_stored(), 0)

    def test_system_manager_cannot_enable_through_the_api(self):
        with _as_system_manager():
            with self.assertRaisesRegex(frappe.PermissionError, "contact Administrator"):
                discovery.toggle_chat(1)
        self.assertEqual(_stored(), 0)

    def test_administrator_can_enable(self):
        self.assertTrue(discovery.toggle_chat(1)["enabled"])
        self.assertEqual(_stored(), 1)

    def test_system_manager_can_still_save_other_settings(self):
        self._pick(TEST_USER)
        for stored in (0, 1):
            self._store(stored)
            with _as_system_manager():
                settings = frappe.get_single(SETTINGS)
                settings.audit_log_retention_days = 77 + stored
                settings.save()
            self.assertEqual(
                frappe.db.get_single_value(SETTINGS, "audit_log_retention_days", cache=False), 77 + stored
            )
            self.assertEqual(_stored(), stored)

    def test_system_manager_can_disable(self):
        self._store(1)
        with _as_system_manager():
            discovery.toggle_chat(0)
        self.assertEqual(_stored(), 0)

    def test_chat_card_and_settings_message(self):
        with _as_system_manager():
            self.assertFalse(discovery.get_chat_status()["can_toggle"])
            self.assertFalse(discovery.should_show_banner())
            chat_settings = frappe.get_single("FAC Chat Settings")
            chat_settings.run_method("onload")
            self.assertTrue(chat_settings.get_onload("chat_blocked"))
        self.assertTrue(discovery.get_chat_status()["can_toggle"])

    def test_only_picked_users_see_the_robot(self):
        self._store(1)
        for picked in ((), (TEST_USER,)):
            self._pick(*picked)
            with _as_system_manager():
                self.assertEqual(can_use_faco()["show_widget"], bool(picked))
                self.assertEqual(discovery.get_chat_status()["can_use"], bool(picked))
        self._pick()
        self.assertTrue(can_use_faco()["show_widget"], "Administrator needs no row")

    def test_copilot_page_is_not_found_for_other_users(self):
        self._store(1)
        with _as_system_manager():
            self.assertRaises(frappe.PageDoesNotExistError, copilot.get_context, frappe._dict())

    def test_a_404_on_copilot_is_not_remembered_for_the_next_user(self):
        # Production: developer mode is off, so Frappe may answer a repeated 404 from its cache.
        conf = patch.dict(frappe.conf, {"developer_mode": 0, "disable_website_cache": 0})
        conf.start()
        self.addCleanup(conf.stop)
        set_request(method="GET", path="/copilot")
        self.addCleanup(frappe.cache.hdel, "website_404", frappe.local.request.url)
        self.addCleanup(setattr, frappe.local, "no_cache", 0)

        def status():
            frappe.local.no_cache = 0  # as at the start of every request
            return get_response("/copilot").status_code

        self._store(0)
        self.assertEqual(status(), 404)
        self._store(1)
        self.assertEqual(status(), 200, "chat was just switched on")
        with _as_system_manager():
            self.assertEqual(status(), 404)
        self.assertEqual(status(), 200, "another user was refused before")

    def test_a_seat_alone_does_not_give_chat(self):
        # Production: FAC Cloud answers this for a user seated in the chat's own Settings > Users.
        client = Mock(spec=["get_user_auth_status"])
        client.get_user_auth_status.return_value = {"user_exists": True, "user_status": "Active"}
        frappe.cache.delete_value(f"faco_member:{TEST_USER}")
        self.addCleanup(frappe.cache.delete_value, f"faco_member:{TEST_USER}")
        with patch(
            "frappe_assistant_core.chat.fac_cloud_client.get_fac_cloud_client",
            autospec=True,
            return_value=client,
        ):
            self.assertFalse(_is_faco_member(TEST_USER))
            self._pick(TEST_USER)
            self.assertTrue(_is_faco_member(TEST_USER))

    def test_system_manager_cannot_pick_users(self):
        with _as_system_manager():
            settings = frappe.get_single(SETTINGS)
            settings.append("fac_chat_users", {"user": TEST_USER})
            with self.assertRaisesRegex(frappe.PermissionError, "contact Administrator"):
                settings.save()
        self.assertFalse(frappe.db.exists("FAC Chat User", {"user": TEST_USER}))

    def test_system_manager_cannot_add_a_row_through_the_api(self):
        # POST /api/resource/FAC Chat User inserts the row without saving the settings.
        row = frappe.get_doc(
            {
                "doctype": "FAC Chat User",
                "user": TEST_USER,
                "parent": SETTINGS,
                "parenttype": SETTINGS,
                "parentfield": "fac_chat_users",
            }
        )
        with _as_system_manager():
            with self.assertRaisesRegex(frappe.PermissionError, "contact Administrator"):
                row.insert()
        self.assertFalse(frappe.db.exists("FAC Chat User", {"user": TEST_USER}))
