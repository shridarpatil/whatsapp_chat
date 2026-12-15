import re
import json
import frappe
from frappe.geo.country_info import get_country_info


def with_country_code(number):
    """Return number as +<country code><number>, using the default country's ISD code if missing."""
    raw = (number or "").strip()
    if not raw:
        return ""
    if raw.startswith("+"):
        return "+" + re.sub(r"\D", "", raw)
    digits = re.sub(r"\D", "", raw)
    if raw.startswith("00"):
        return "+" + digits[2:]
    country = frappe.db.get_single_value("System Settings", "country") or frappe.defaults.get_global_default("country")
    isd = (get_country_info(country).get("isd") if country else "") or ""
    isd_digits = re.sub(r"\D", "", isd)
    digits = digits.lstrip("0")
    # 10 digit local number -> prefix ISD; longer numbers assumed to already carry a code
    if isd_digits and len(digits) <= 10:
        digits = isd_digits + digits
    return "+" + digits


@frappe.whitelist()
def get_contact_number(contact):
    """Mobile number (with country code) of an ERPNext Contact."""
    doc = frappe.get_doc("Contact", contact)
    number = doc.mobile_no or doc.phone
    if not number:
        for row in doc.phone_nos or []:
            if row.is_primary_mobile_no or row.phone:
                number = row.phone
                break
    return {
        "contact_name": " ".join(filter(None, [doc.first_name, doc.last_name])) or doc.name,
        "mobile_no": with_country_code(number),
    }



@frappe.whitelist()
def create(contact_name, mobile_no, email=None, users=None):
    """Create contact (or return the existing one for this number)."""
    # Stored as digits only (e.g. 919876543210) - same format WhatsApp uses in WhatsApp Message
    mobile_no = with_country_code(mobile_no).lstrip("+")
    existing = frappe.db.get_value("WhatsApp Contact", {"mobile_no": ["in", [mobile_no, "+" + mobile_no]]})
    if existing:
        return existing
    if isinstance(users, str):
        users = json.loads(users or "[]")
    users = users or ([email] if email else [])
    frappe.get_doc({
        "doctype": "WhatsApp Contact",
        "contact_name": contact_name,
        "mobile_no": mobile_no,
        "email": users[0] if users else None,
        "assigned_users": [{"user": u} for u in users],
    }).save()
    return frappe.db.get_value("WhatsApp Contact", {"mobile_no": mobile_no})


@frappe.whitelist()
def get(email):
    """Get all contacts assigned to email (primary or in assigned users) or unassigned."""
    names = set(frappe.get_all("WhatsApp Contact", filters={"email": ["in", [email, ""]]}, pluck="name"))
    names |= set(frappe.get_all(
        "WhatsApp Contact User",
        filters={"user": email, "parenttype": "WhatsApp Contact"},
        pluck="parent",
    ))
    if not names:
        return []
    return frappe.db.get_all(
        "WhatsApp Contact",
        filters={"name": ["in", list(names)]},
        fields=["*"],
        order_by="modified desc",
    )


@frappe.whitelist()
def get_assignees(room):
    return frappe.get_doc("WhatsApp Contact", room).get_assignees()


@frappe.whitelist()
def assign(room, users):
    """Replace the users a chat is assigned to. Allowed for System Manager or current assignees."""
    if isinstance(users, str):
        users = json.loads(users or "[]")
    users = [u for u in dict.fromkeys(users or []) if u]
    if not users:
        frappe.throw("Please select at least one user.")

    doc = frappe.get_doc("WhatsApp Contact", room)
    current = doc.get_assignees()
    if (
        "System Manager" not in frappe.get_roles()
        and frappe.session.user not in current
        and current
    ):
        frappe.throw("You are not allowed to change the assignment of this chat.", frappe.PermissionError)

    # Only System Manager can remove/replace the primary owner; others keep them first
    primary = doc.email
    if primary and "System Manager" not in frappe.get_roles():
        users = [primary] + [u for u in users if u != primary]

    added = [u for u in users if u not in current]
    doc.set("assigned_users", [{"user": u} for u in users])
    doc.email = users[0]
    doc.save(ignore_permissions=True)

    for u in added:
        frappe.publish_realtime(
            "new_room_creation",
            {
                "user": u,
                "room_name": doc.contact_name,
                "room": doc.name,
                "user_email": doc.mobile_no,
                "last_message": doc.last_message,
                "is_read": doc.is_read,
                "room_type": "Direct",
                "opposite_person_email": doc.mobile_no,
            },
            user=u,
        )
    return doc.get_assignees()
