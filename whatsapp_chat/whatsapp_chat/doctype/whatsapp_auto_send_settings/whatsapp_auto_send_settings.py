import frappe
from frappe import _
from frappe.model.document import Document


class WhatsAppAutoSendSettings(Document):
	def validate(self):
		seen = set()
		for row in self.rules:
			self._validate_template(row)
			self._validate_print_format(row)
			# One default per DocType, so whoever reads the table gets a single answer
			if row.enabled:
				if row.reference_doctype in seen:
					frappe.throw(
						_("Row {0}: {1} is already enabled in another row.").format(
							row.idx, row.reference_doctype
						)
					)
				seen.add(row.reference_doctype)

	def _validate_template(self, row):
		for_doctype = frappe.db.get_value("WhatsApp Templates", row.whatsapp_template, "for_doctype")
		if for_doctype and for_doctype != row.reference_doctype:
			frappe.throw(
				_("Row {0}: Template {1} is only for {2}.").format(
					row.idx, row.whatsapp_template, for_doctype
				)
			)

	def _validate_print_format(self, row):
		if not row.print_format:
			return

		if frappe.db.get_value("Print Format", row.print_format, "doc_type") != row.reference_doctype:
			frappe.throw(
				_("Row {0}: Print Format {1} is not for {2}.").format(
					row.idx, row.print_format, row.reference_doctype
				)
			)
