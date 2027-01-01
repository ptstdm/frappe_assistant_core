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

"""One user who gets FAC Chat; rows of "FAC Chat Users" on Assistant Core Settings."""

from frappe.model.document import Document

from frappe_assistant_core.chat.gate import can_enable_chat, throw_contact_administrator


class FACChatUser(Document):
    def validate(self):
        # Runs only when a row is saved on its own through the API; the settings form checks its rows itself.
        if not can_enable_chat():
            throw_contact_administrator()
