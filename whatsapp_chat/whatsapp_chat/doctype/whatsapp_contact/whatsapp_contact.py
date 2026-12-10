# Copyright (c) 2024, shridhar patil and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document


class WhatsAppContact(Document):

	def after_insert(self):
		# Only surface the conversation live once the contact has actually
		# replied. A contact created by an outbound template (no inbound reply
		# yet) must not pop into the chat list until the first reply arrives.
		has_reply = frappe.db.exists(
			"WhatsApp Message", {"from": self.mobile_no, "type": "Incoming"}
		)
		if self.email and has_reply:
			frappe.publish_realtime(
				"new_room_creation", 
				{
					"user": self.email,  
					"room_name": self.contact_name
				}, 
				user=self.email
			)

	pass
