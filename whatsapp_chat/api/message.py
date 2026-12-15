import re
import json
import frappe
import mimetypes
from frappe.utils import now_datetime, time_diff_in_seconds

SESSION_WINDOW_SECONDS = 24 * 60 * 60


def _digits(number):
    return re.sub(r"\D", "", number or "")


def _last_incoming_creation(mobile_no):
    """Creation of the latest incoming message from this number."""
    number = _digits(mobile_no)
    if not number:
        return None
    return frappe.db.get_value(
        "WhatsApp Message",
        {"type": "Incoming", "from": ["in", [number, "+" + number, mobile_no]]},
        "creation",
        order_by="creation desc",
    )


def _window_open(mobile_no):
    last = _last_incoming_creation(mobile_no)
    return bool(last) and time_diff_in_seconds(now_datetime(), last) < SESSION_WINDOW_SECONDS


@frappe.whitelist()
def get_session_status(mobile_no):
    """Tell whether free-form messages are allowed (24 hr customer service window)."""
    last = _last_incoming_creation(mobile_no)
    open_ = bool(last) and time_diff_in_seconds(now_datetime(), last) < SESSION_WINDOW_SECONDS
    return {"window_open": open_, "last_incoming": last}


@frappe.whitelist()
def get_templates():
    """Approved templates usable from chat, with their parameter count."""
    rows = frappe.get_all(
        "WhatsApp Templates",
        filters={"status": ["in", ["APPROVED", "Approved"]]},
        fields=["name", "template_name", "template", "header_type", "sample_values", "language_code"],
        order_by="template_name asc",
    )
    for r in rows:
        r["param_count"] = len(set(re.findall(r"\{\{\s*(\d+)\s*\}\}", r.template or "")))
    return rows


def _render_template(template_body, params):
    text = template_body or ""
    for i, val in enumerate(params, start=1):
        text = re.sub(r"\{\{\s*%d\s*\}\}" % i, str(val), text)
    return text


@frappe.whitelist()
def send_template(mobile_no, template, params=None):
    """Send an approved template (works outside the 24 hr window too)."""
    if isinstance(params, str):
        params = json.loads(params or "[]")
    params = params or []

    tpl = frappe.get_doc("WhatsApp Templates", template)
    if tpl.header_type in ("IMAGE", "DOCUMENT") and not tpl.sample:
        frappe.throw("This template needs a header file and has no sample attached.")

    body_param = {str(i): v for i, v in enumerate(params, start=1)} if params else None
    doc = frappe.get_doc({
        "doctype": "WhatsApp Message",
        "to": mobile_no,
        "type": "Outgoing",
        "message_type": "Template",
        "content_type": "text",
        "template": template,
        "message": _render_template(tpl.template, params),
        "body_param": json.dumps(body_param) if body_param else None,
    })
    doc.flags.ignore_permissions = False
    doc.save()
    return doc.name



@frappe.whitelist()
def get_all(room: str, user_no: str):
    """Get all the messages of a particular room

    Args:
        room (str): Room's name.

    """
    return frappe.db.sql("""
        SELECT m.creation,
        case
            when m.`to` <> '' then m.`to`
            else
            'Administrator'
        end as sender_user_no,
        case
            when COALESCE(m.content_type, 'text') = 'text' then COALESCE(m.message, '')
            else COALESCE(m.attach, m.message, '')
        end as content,
        case
            when COALESCE(m.content_type, 'text') <> 'text' then m.message
            else NULL
        end as caption,
        COALESCE(m.content_type, 'text') as content_type,
        case when m.type = 'Outgoing' then m.owner else NULL end as sent_by,
        case when m.type = 'Outgoing' then u.full_name else NULL end as sent_by_name,
        case when m.type = 'Outgoing' then u.user_image else NULL end as sent_by_image
        from `tabWhatsApp Message` m
        left join `tabUser` u on u.name = m.owner
        where (m.`to` in %(nums)s or m.`from` in %(nums)s)
        order by m.creation asc
    """, {"nums": (_digits(user_no), "+" + _digits(user_no), user_no)}, as_dict=True)


@frappe.whitelist()
def mark_as_read(room):
    """Mark messages as read in local DB and optionally send read receipts to WhatsApp."""
    try:
        # Update local contact status
        frappe.db.set_value("WhatsApp Contact", room, "is_read", 1, update_modified=False)
        frappe.db.commit()

        # Send read receipts to WhatsApp if enabled
        send_whatsapp_read_receipts(room)
    except Exception:
        pass  # Ignore concurrent update errors
    return "ok"


def send_whatsapp_read_receipts(room):
    """Send read receipts to WhatsApp for unread incoming messages."""
    try:
        # Get the contact's mobile number
        contact = frappe.get_doc("WhatsApp Contact", room)
        if not contact.mobile_no:
            return

        # Find unread incoming messages for this contact
        unread_messages = frappe.get_all(
            "WhatsApp Message",
            filters={
                "from": contact.mobile_no,
                "type": "Incoming",
                "status": ["not in", ["marked as read"]]
            },
            fields=["name", "whatsapp_account"],
            order_by="creation desc",
            limit=10
        )

        if not unread_messages:
            return

        # Check if auto read receipt is enabled for the account
        for msg in unread_messages:
            if not msg.whatsapp_account:
                continue

            allow_auto_read = frappe.db.get_value(
                "WhatsApp Account",
                msg.whatsapp_account,
                "allow_auto_read_receipt"
            )

            if allow_auto_read:
                try:
                    msg_doc = frappe.get_doc("WhatsApp Message", msg.name)
                    msg_doc.send_read_receipt()
                except Exception as e:
                    frappe.log_error(f"Failed to send read receipt for {msg.name}: {str(e)}", "WhatsApp Chat Read Receipt")
    except Exception as e:
        frappe.log_error(f"send_whatsapp_read_receipts error: {str(e)}", "WhatsApp Chat Read Receipt")



@frappe.whitelist()
def send(content, user, room, user_no, attachment=None):
    if not _window_open(user_no):
        frappe.throw(
            "24 hours have passed since the customer's last message. Please send a template message instead.",
            title="Template required",
        )
    content_type = "text"
    if attachment:
        file_type = mimetypes.guess_type(content)[0]
        if file_type in ["image/apng","image/avif","image/gif","image/jpeg","image/png","image/svg","image/webp"]:
            content_type = 'image'
        elif file_type in ["application/pdf", "application/vnd.ms-powerpoint", "application/msword", "application/vnd.ms-excel", "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "application/vnd.openxmlformats-officedocument.presentationml.presentation", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"]:
            content_type = "document"
        elif file_type in ["audio/aac", "audio/mp4", "audio/mpeg", "audio/amr", "audio/ogg"]:
            content_type = 'audio'
        elif file_type in ["video/mp4", "video/3gp"]:
            content_type = "video"

        frappe.get_doc({
            "doctype": "WhatsApp Message",
            "to": user_no,
            "type": "Outgoing",
            "attach": content,
            "content_type": content_type
        }).save()
    else:
        frappe.get_doc({
            "doctype": "WhatsApp Message",
            "to": user_no,
            "type": "Outgoing",
            "message": content,
            "content_type": content_type
        }).save()

    return "ok"


_NAME_FIELDS = (
    "customer_name", "party_name", "supplier_name", "employee_name", "lead_name",
    "contact_display", "full_name", "student_name", "patient_name", "member_name",
    "first_name", "title",
)


def _name_from_contact(number):
    """Name (first + middle + last) of the ERPNext Contact that owns this number."""
    try:
        last10 = _digits(number)[-10:]
        if len(last10) < 10:
            return None
        rows = frappe.db.sql(
            """
            SELECT c.first_name, c.middle_name, c.last_name
            FROM `tabContact` c
            LEFT JOIN `tabContact Phone` p ON p.parent = c.name AND p.parenttype = 'Contact'
            WHERE RIGHT(REGEXP_REPLACE(IFNULL(p.phone, ''), '[^0-9]', ''), 10) = %(n)s
               OR RIGHT(REGEXP_REPLACE(IFNULL(c.mobile_no, ''), '[^0-9]', ''), 10) = %(n)s
               OR RIGHT(REGEXP_REPLACE(IFNULL(c.phone, ''), '[^0-9]', ''), 10) = %(n)s
            ORDER BY c.modified DESC
            LIMIT 1
            """,
            {"n": last10},
            as_dict=True,
        )
        if rows:
            name = " ".join(x for x in (rows[0].first_name, rows[0].middle_name, rows[0].last_name) if x)
            return name or None
    except Exception:
        frappe.log_error(title="WhatsApp Chat: contact lookup by number failed")
    return None


def _name_from_reference(doc):
    """Contact name from the document a message was sent from (e.g. Sales Invoice -> customer_name).

    Never raises: a lookup problem must not stop the chat from being created.
    """
    try:
        contact_name = _name_from_contact(doc.get("to"))
        if contact_name:
            return contact_name
        ref_dt, ref_dn = doc.get("reference_doctype"), doc.get("reference_name")
        if not (ref_dt and ref_dn and frappe.db.exists(ref_dt, ref_dn)):
            return None
        meta = frappe.get_meta(ref_dt)
        fields = [
            f for f in _NAME_FIELDS
            if meta.has_field(f) and meta.get_field(f).fieldtype in ("Data", "Small Text", "Read Only")
        ]
        if fields:
            values = frappe.db.get_value(ref_dt, ref_dn, fields, as_dict=True) or {}
            for f in fields:
                if values.get(f):
                    return values[f]
    except Exception:
        frappe.log_error(title="WhatsApp Chat: contact name lookup failed")
    return None


def last_message(doc, method):
    if doc.type == 'Outgoing':
        mobile_no = doc.to
    else:
        mobile_no = doc.get("from")


    if not mobile_no:
        return "ok"
    digits = _digits(mobile_no)
    contact_name = frappe.db.get_value(
        "WhatsApp Contact", filters={"mobile_no": ["in", [digits, "+" + digits, mobile_no]]}
    )
    if contact_name:
        chat_doc = frappe.get_doc("WhatsApp Contact", contact_name)
        # Name was just the number (chat auto-created earlier): upgrade it once we know who it is
        if _digits(chat_doc.contact_name) == digits:
            better = doc.get("profile_name") or (doc.type == 'Outgoing' and _name_from_reference(doc))
            if better:
                chat_doc.contact_name = better
        chat_doc.last_message = doc.message
        chat_doc.is_read = 0
        chat_doc.save(ignore_permissions=True)
    else:
        chat_doc = frappe.get_doc({
            "doctype": "WhatsApp Contact",
            "mobile_no": digits,
            "last_message": doc.message,
            "contact_name": doc.get("profile_name") or (doc.type == 'Outgoing' and _name_from_reference(doc)) or digits,
            "is_read": 0
        })
        # Chat started by us (e.g. template): assign it to the user who sent it
        if doc.type == 'Outgoing' and doc.owner not in ("Administrator", "Guest"):
            chat_doc.email = doc.owner
            chat_doc.append("assigned_users", {"user": doc.owner})
        chat_doc.save(ignore_permissions=True)

    if doc.type == 'Outgoing':
        sender = frappe.db.get_value(
            "User", doc.owner, ["full_name", "user_image"], as_dict=True
        ) or {}
        out_data = {
            "name": doc.name,
            "outgoing": 1,
            "content": doc.attach if doc.content_type not in (None, "", "text") and doc.attach else (doc.message or ''),
            "caption": doc.message if doc.content_type not in (None, "", "text") else None,
            "creation": frappe.utils.now(),
            "room": chat_doc.name,
            "sent_by": doc.owner,
            "sent_by_name": sender.get("full_name") or doc.owner,
            "sent_by_image": sender.get("user_image"),
        }
        # Show what one user sent to everyone else on this chat
        for assignee in chat_doc.get_assignees() or [None]:
            frappe.publish_realtime(chat_doc.name, out_data, user=assignee, after_commit=True)
    else:
        message_data = {
            "name": doc.name,
            "content": doc.message or doc.attach or '',
            "creation": frappe.utils.now(),
            "room": chat_doc.name,
            "contact_name": chat_doc.contact_name,
            "sender_user_no": mobile_no,
            "user": "Guest"
        }
        # Unassigned chats are visible to every user, so broadcast to all of them
        assignees = chat_doc.get_assignees() or [None]
        for assignee in assignees:
            # Notify chat list
            frappe.publish_realtime("latest_chat_updates", message_data, user=assignee, after_commit=True)
            # Notify open chat room
            frappe.publish_realtime(chat_doc.name, message_data, user=assignee, after_commit=True)

    return "ok"


def sync_existing_messages():
    """Create WhatsApp Contacts for numbers that already have WhatsApp Messages
    (messages sent/received before this app was installed). Safe to run repeatedly."""
    rows = frappe.db.sql(
        """
        SELECT
            CASE WHEN type = 'Outgoing' THEN `to` ELSE `from` END AS number,
            MAX(profile_name) AS profile_name,
            MAX(creation) AS last_creation
        FROM `tabWhatsApp Message`
        WHERE COALESCE(CASE WHEN type = 'Outgoing' THEN `to` ELSE `from` END, '') <> ''
        GROUP BY number
        """,
        as_dict=True,
    )
    created = 0
    for r in rows:
        digits = _digits(r.number)
        if not digits or frappe.db.exists(
            "WhatsApp Contact", {"mobile_no": ["in", [digits, "+" + digits, r.number]]}
        ):
            continue
        last = frappe.db.sql(
            """SELECT COALESCE(message, attach, '') FROM `tabWhatsApp Message`
            WHERE (`to` = %(n)s OR `from` = %(n)s) ORDER BY creation DESC LIMIT 1""",
            {"n": r.number},
        )
        frappe.get_doc({
            "doctype": "WhatsApp Contact",
            "mobile_no": digits,
            "contact_name": r.profile_name or digits,
            "last_message": last[0][0] if last else "",
            "is_read": 1,
        }).insert(ignore_permissions=True)
        created += 1
    frappe.db.commit()
    return created
