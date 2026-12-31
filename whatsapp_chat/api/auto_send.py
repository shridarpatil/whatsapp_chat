"""Send the template set in WhatsApp Auto Send Settings when a document is submitted."""

import json

import frappe
from frappe import _

from whatsapp_chat.api.message import (
    _count_template_params,
    _create_public_pdf,
    _render_template,
    _with_isd,
)


def on_submit(doc, method=None):
    """Queue the messages. Nothing here may stop the document from being submitted."""
    if not doc.get("custom_contacts") or not _get_rule(doc.doctype):
        return
    frappe.enqueue(
        "whatsapp_chat.api.auto_send.send_to_contacts",
        queue="short",
        enqueue_after_commit=True,
        reference_doctype=doc.doctype,
        reference_name=doc.name,
    )


def _get_rule(reference_doctype):
    return frappe.db.get_value(
        "WhatsApp Auto Send Rule",
        {
            "parent": "WhatsApp Auto Send Settings",
            "reference_doctype": reference_doctype,
            "enabled": 1,
        },
        ["whatsapp_template", "print_format"],
        as_dict=True,
    )


def send_to_contacts(reference_doctype, reference_name):
    """Background job: one message per custom_contacts row. A failed row does not stop the rest."""
    rule = _get_rule(reference_doctype)
    doc = frappe.get_doc(reference_doctype, reference_name)
    if not rule or doc.docstatus != 1:
        return

    title = f"WhatsApp Auto Send failed: {reference_name}"
    try:
        tpl = frappe.get_doc("WhatsApp Templates", rule.whatsapp_template)
        if tpl.status not in ("APPROVED", "Approved"):
            frappe.throw(_("Template {0} is not approved.").format(tpl.name))
        param_count = _count_template_params(tpl.template)
        if param_count > 1:
            frappe.throw(
                _("Template {0} has {1} parameters. Only the contact name can be filled.").format(
                    tpl.name, param_count
                )
            )
        file_url = None
        if tpl.header_type == "DOCUMENT":
            file_url = _create_public_pdf(reference_doctype, reference_name, rule.print_format)
    except Exception:
        frappe.db.rollback()
        frappe.log_error(title, reference_doctype=reference_doctype, reference_name=reference_name)
        return

    sent = set()
    for row in doc.custom_contacts:
        number = (row.whatsapp_number or "").strip()
        if not number:
            continue
        try:
            # Add the country code here: the message is sent before the before_insert hook runs
            to = _with_isd(number)
            contact_name = (row.contact_name or "").strip() or doc.get("customer_name") or to
            if (to, contact_name) in sent:
                continue
            _send(doc, tpl, to, contact_name, param_count, file_url)
            sent.add((to, contact_name))
            frappe.db.commit()  # nosemgrep: frappe-manual-commit -- message has already left
        except Exception:
            frappe.db.rollback()
            frappe.log_error(
                f"{title} (row {row.idx})",
                reference_doctype=reference_doctype,
                reference_name=reference_name,
            )


def _send(doc, tpl, to, contact_name, param_count, file_url):
    params = [contact_name] if param_count else []
    frappe.get_doc(
        {
            "doctype": "WhatsApp Message",
            "to": to,
            "type": "Outgoing",
            "message_type": "Template",
            "content_type": "document" if file_url else "text",
            "use_template": 1,
            "template": tpl.name,
            "reference_doctype": doc.doctype,
            "reference_name": doc.name,
            "profile_name": contact_name,
            "attach": file_url,
            "message": _render_template(tpl.template, params),
            "body_param": json.dumps({"1": contact_name}) if params else None,
            "template_parameters": json.dumps(params) if params else None,
        }
    ).insert(ignore_permissions=True)
