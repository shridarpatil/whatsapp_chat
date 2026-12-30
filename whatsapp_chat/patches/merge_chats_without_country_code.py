import frappe

from whatsapp_chat.api.message import _digits, _with_isd


def execute():
    """Merge chats of numbers saved without country code into the chat that has it."""
    numbers = frappe.db.sql_list(
        "SELECT DISTINCT `to` FROM `tabWhatsApp Message` WHERE type = 'Outgoing' AND IFNULL(`to`, '') <> ''"
    )
    for number in numbers:
        full = _with_isd(number)
        if full and full != _digits(number):
            frappe.db.sql(
                "UPDATE `tabWhatsApp Message` SET `to` = %s WHERE type = 'Outgoing' AND `to` = %s",
                (full, number),
            )

    for row in frappe.get_all("WhatsApp Contact", fields=["name", "mobile_no"]):
        full = _with_isd(row.mobile_no or "")
        if not full or full == _digits(row.mobile_no):
            continue
        target = frappe.db.get_value("WhatsApp Contact", {"mobile_no": ["in", [full, "+" + full]]})
        if not target:
            frappe.db.set_value("WhatsApp Contact", row.name, "mobile_no", full, update_modified=False)
            continue
        _merge(row.name, target)


def _merge(source_name, target_name):
    source = frappe.get_doc("WhatsApp Contact", source_name)
    target = frappe.get_doc("WhatsApp Contact", target_name)

    for user in source.get_assignees():
        if user not in target.get_assignees():
            target.append("assigned_users", {"user": user})
    # Keep a real name over a bare number
    if _digits(target.contact_name) == _digits(target.mobile_no):
        target.contact_name = source.contact_name
    if source.modified > target.modified:
        target.last_message = source.last_message
    target.save(ignore_permissions=True)
    frappe.delete_doc("WhatsApp Contact", source_name, ignore_permissions=True, force=True)
