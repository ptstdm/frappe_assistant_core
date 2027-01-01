# Frappe Assistant Core - AI Assistant integration for Frappe Framework
# Copyright (C) 2025 Paul Clinton
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.

"""Only Administrator can switch FAC Chat on (AssistantCoreSettings.validate)."""

from contextlib import contextmanager
from unittest.mock import patch

import frappe

from frappe_assistant_core.chat.api import discovery
from frappe_assistant_core.chat.gate import clear_chat_gate_cache
from frappe_assistant_core.tests.base_test import BaseAssistantTest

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
