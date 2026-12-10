import frappe
from frappe.tests import IntegrationTestCase

from whatsapp_chat.api import contacts, message


class TestWhatsAppChatAccess(IntegrationTestCase):
	"""A chat agent must not read another agent's conversation."""

	NUMBER = "910000000099"

	def setUp(self):
		self.agent_a = self._ensure_user("wa_agent_a@example.com")
		self.agent_b = self._ensure_user("wa_agent_b@example.com")

		existing = frappe.db.get_value("WhatsApp Contact", {"mobile_no": self.NUMBER})
		if existing:
			frappe.delete_doc("WhatsApp Contact", existing, force=True, ignore_permissions=True)

		contact = frappe.get_doc({
			"doctype": "WhatsApp Contact",
			"mobile_no": self.NUMBER,
			"contact_name": self.NUMBER,
			"email": self.agent_b,
			"is_read": 0,
			"last_message": "hi",
		})
		contact.db_insert()
		self.room = contact.name

		msg = frappe.get_doc({
			"doctype": "WhatsApp Message",
			"type": "Incoming",
			"from": self.NUMBER,
			"message": "hello",
			"content_type": "text",
		})
		msg.flags.in_insert = True
		msg.db_insert()

	def tearDown(self):
		frappe.set_user("Administrator")

	def _ensure_user(self, email):
		if not frappe.db.exists("User", email):
			frappe.get_doc({
				"doctype": "User",
				"email": email,
				"first_name": email.split("@")[0],
				"send_welcome_email": 0,
			}).insert(ignore_permissions=True)
		return email

	def test_other_agent_cannot_read_thread(self):
		frappe.set_user(self.agent_a)
		self.assertRaises(frappe.PermissionError, message.get_all, self.room, self.NUMBER)

	def test_owner_can_read_thread(self):
		frappe.set_user(self.agent_b)
		self.assertTrue(len(message.get_all(self.room, self.NUMBER)) >= 1)

	def test_get_ignores_spoofed_email(self):
		frappe.set_user(self.agent_a)
		numbers = [c.get("mobile_no") for c in contacts.get(self.agent_b)]
		self.assertNotIn(self.NUMBER, numbers)
