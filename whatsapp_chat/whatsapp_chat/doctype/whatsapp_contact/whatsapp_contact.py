# Copyright (c) 2024, shridhar patil and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document


class WhatsAppContact(Document):

	def validate(self):
		# `email` stays as the primary assignee and is always part of assigned_users
		users = [r.user for r in self.get("assigned_users") or []]
		if self.email and self.email not in users:
			self.append("assigned_users", {"user": self.email})
		elif not self.email and users:
			self.email = users[0]

	def get_assignees(self):
		return list({r.user for r in self.get("assigned_users") or []} | ({self.email} if self.email else set()))

	def after_insert(self):
		for user in self.get_assignees():
			frappe.publish_realtime(
				"new_room_creation",
				{
					"user": user,
					"room_name": self.contact_name,
					"room": self.name,
					"user_email": self.mobile_no,
					"last_message": self.last_message,
					"is_read": 0,
					"room_type": "Direct",
					"opposite_person_email": self.mobile_no,
				},
				user=user,
			)
