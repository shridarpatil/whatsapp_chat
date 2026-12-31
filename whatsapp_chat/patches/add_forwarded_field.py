from frappe.custom.doctype.custom_field.custom_field import create_custom_field


def execute():
    create_custom_field(
        "WhatsApp Message",
        {
            "fieldname": "forwarded",
            "fieldtype": "Check",
            "label": "Forwarded",
            "default": "0",
            "read_only": 1,
            "no_copy": 1,
            "insert_after": "is_reply",
        },
    )
