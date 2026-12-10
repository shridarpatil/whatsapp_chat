import frappe



@frappe.whitelist()
def create(contact_name, mobile_no, email):
    """Create contact."""
    frappe.get_doc({
        "doctype": "WhatsApp Contact",
        "contact_name": contact_name,
        "mobile_no": mobile_no,
        "email": email
    }).save()
    return "email"


@frappe.whitelist()
def get(email):
    """Get all contacts assigned to email.

    A conversation is only listed once the contact has replied at least once,
    so a contact we have only sent an outbound template to (no inbound message
    yet) stays hidden until the first reply arrives.
    """
    contacts = frappe.db.get_all(
        "WhatsApp Contact",
        filters={"email": ['in', [email, '']]},
        fields=["*"])
    if not contacts:
        return contacts

    mobile_nos = [c.mobile_no for c in contacts if c.mobile_no]
    replied = set()
    if mobile_nos:
        rows = frappe.get_all(
            "WhatsApp Message",
            filters={"from": ["in", mobile_nos], "type": "Incoming"},
            fields=["`from` as mobile_no"],
            distinct=True)
        replied = {r.mobile_no for r in rows}

    return [c for c in contacts if c.mobile_no in replied]

