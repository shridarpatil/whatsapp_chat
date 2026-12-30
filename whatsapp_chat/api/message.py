import re
import json
import frappe

from whatsapp_chat.api.file_names import names_in_payload, set_file_name
import mimetypes
from frappe.utils import now_datetime, time_diff_in_seconds

SESSION_WINDOW_SECONDS = 24 * 60 * 60


def _digits(number):
    return re.sub(r"\D", "", number or "")


def _with_isd(number):
    """Digits of an outgoing number, with the default country code if it was left out.

    Incoming messages always carry the code, so without this the same person gets two chats.
    """
    from whatsapp_chat.api.contacts import with_country_code

    digits = _digits(number)
    if not digits or number.strip().startswith("+") or len(digits.lstrip("0")) > 10:
        return digits
    # Some countries have full numbers of 10 digits or less: trust one we have received from
    if frappe.db.exists("WhatsApp Message", {"type": "Incoming", "from": digits}):
        return digits
    return with_country_code(number).lstrip("+")


def normalize_to(doc, method=None):
    """before_insert hook: store `to` in the same format WhatsApp uses for `from`."""
    if doc.type == "Outgoing" and doc.to:
        doc.to = _with_isd(doc.to) or doc.to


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


def _count_template_params(template_body):
    return len(set(re.findall(r"\{\{\s*(\d+)\s*\}\}", template_body or "")))


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def form_template_query(doctype, txt, searchfield, start, page_len, filters):
    """Return approved WhatsApp Templates for the given doctype or common (empty for_doctype)."""
    ref_doctype = (filters or {}).get("for_doctype") or ""
    return frappe.db.sql(
        """
        SELECT
            name,
            template_name,
            IF(IFNULL(for_doctype, '') = '', %(common_label)s, for_doctype) AS scope
        FROM `tabWhatsApp Templates`
        WHERE status IN ('APPROVED', 'Approved')
          AND (IFNULL(for_doctype, '') = '' OR for_doctype = %(ref_doctype)s)
          AND (name LIKE %(txt)s OR template_name LIKE %(txt)s)
        ORDER BY
            CASE WHEN for_doctype = %(ref_doctype)s THEN 0 ELSE 1 END,
            template_name ASC
        LIMIT %(page_len)s OFFSET %(start)s
        """,
        {
            "ref_doctype": ref_doctype,
            "common_label": frappe._("Common"),
            "txt": f"%{txt}%",
            "page_len": frappe.utils.cint(page_len) or 20,
            "start": frappe.utils.cint(start) or 0,
        },
    )


@frappe.whitelist()
def get_form_template_details(template, reference_doctype, reference_name):
    """Return template metadata and any safely resolved parameter defaults for a document."""
    frappe.has_permission(reference_doctype, "read", reference_name, throw=True)
    tpl = frappe.get_doc("WhatsApp Templates", template)
    param_count = _count_template_params(tpl.template)

    default_params = []
    ref_doc = frappe.get_doc(reference_doctype, reference_name)
    if param_count:
        field_names = [f.strip() for f in (tpl.field_names or "").split(",") if f.strip()]
        for idx in range(param_count):
            val = ""
            if idx < len(field_names) and (not tpl.for_doctype or tpl.for_doctype == reference_doctype):
                field = field_names[idx]
                if ref_doc.meta.has_field(field) or field == "name":
                    val = str(ref_doc.get_formatted(field) or "")
            default_params.append(val)

    print_formats = []
    if tpl.header_type == "DOCUMENT":
        db_formats = frappe.get_all(
            "Print Format",
            filters={"doc_type": reference_doctype, "disabled": 0},
            pluck="name",
            order_by="name asc",
        )
        default_pf = ref_doc.meta.default_print_format or "Standard"
        print_formats = ["Standard"] + [pf for pf in db_formats if pf != "Standard"]
        if default_pf in print_formats:
            print_formats.remove(default_pf)
            print_formats.insert(0, default_pf)

    return {
        "name": tpl.name,
        "template_name": tpl.template_name,
        "template": tpl.template,
        "header_type": tpl.header_type,
        "for_doctype": tpl.for_doctype,
        "param_count": param_count,
        "default_params": default_params,
        "print_formats": print_formats,
    }


def _create_public_pdf(reference_doctype, reference_name, print_format=None):
    ref_doc = frappe.get_doc(reference_doctype, reference_name)
    content = frappe.get_print(
        reference_doctype,
        reference_name,
        print_format=print_format or ref_doc.meta.default_print_format or "Standard",
        doc=ref_doc,
        as_pdf=True,
        letterhead=ref_doc.get("letter_head"),
    )
    safe_name = reference_name.replace("/", "-")
    file_name = f"{safe_name}-{frappe.generate_hash(length=20)}.pdf"
    file_doc = frappe.get_doc(
        {
            "doctype": "File",
            "file_name": file_name,
            "attached_to_doctype": reference_doctype,
            "attached_to_name": reference_name,
            "is_private": 0,
            "content": content,
        }
    ).insert(ignore_permissions=True)
    # Meta downloads the PDF from its URL, so the File must be committed before sending.
    frappe.db.commit()  # nosemgrep: frappe-manual-commit
    return file_doc.file_url


@frappe.whitelist()
def send_form_template(
    to,
    reference_doctype,
    reference_name,
    template,
    params=None,
    print_format=None,
    attach_pdf=1,
):
    """Send an approved doctype-specific or common WhatsApp template from any document form."""
    frappe.has_permission(reference_doctype, "read", reference_name, throw=True)
    if not to:
        frappe.throw(frappe._("Mobile number is required."))

    if isinstance(params, str):
        params = json.loads(params or "[]")
    params = [str(p) for p in (params or [])]

    tpl = frappe.get_doc("WhatsApp Templates", template)
    if tpl.status not in ("APPROVED", "Approved"):
        frappe.throw(frappe._("Template {0} is not approved.").format(tpl.name))
    if tpl.for_doctype and tpl.for_doctype != reference_doctype:
        frappe.throw(
            frappe._("Template {0} is only for {1}.").format(tpl.name, tpl.for_doctype)
        )

    param_count = _count_template_params(tpl.template)
    if param_count and len(params) < param_count:
        frappe.throw(frappe._("Please provide all {0} template parameters.").format(param_count))

    file_url = None
    if tpl.header_type == "DOCUMENT" and frappe.utils.cint(attach_pdf):
        file_url = _create_public_pdf(reference_doctype, reference_name, print_format=print_format)

    body_param = {str(i): v for i, v in enumerate(params, start=1)} if params else None
    msg_doc = frappe.get_doc(
        {
            "doctype": "WhatsApp Message",
            "to": to,
            "type": "Outgoing",
            "message_type": "Template",
            "content_type": "document" if file_url else "text",
            "use_template": 1,
            "template": tpl.name,
            "reference_doctype": reference_doctype,
            "reference_name": reference_name,
            "attach": file_url,
            "message": _render_template(tpl.template, params),
            "body_param": json.dumps(body_param) if body_param else None,
            "template_parameters": json.dumps(params) if params else None,
        }
    )
    msg_doc.flags.ignore_permissions = False
    msg_doc.save()
    return {"name": msg_doc.name, "file_url": file_url}



@frappe.whitelist()
def get_all(room: str, user_no: str):
    """Get all the messages of a particular room

    Args:
        room (str): Room's name.

    """
    rows = frappe.db.sql("""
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
        m.message_id,
        __FORWARDED__ as forwarded,
        case when m.is_reply = 1 and COALESCE(m.content_type, 'text') <> 'reaction'
            then m.reply_to_message_id else NULL end as reply_to_message_id,
        (
            select f.file_name from `tabFile` f
            where f.attached_to_doctype = 'WhatsApp Message'
                and f.attached_to_name = m.name and f.file_url = m.attach
            limit 1
        ) as file_name,
        case when m.type = 'Outgoing' then m.owner else NULL end as sent_by,
        case when m.type = 'Outgoing' then u.full_name else NULL end as sent_by_name,
        case when m.type = 'Outgoing' then u.user_image else NULL end as sent_by_image
        from `tabWhatsApp Message` m
        left join `tabUser` u on u.name = m.owner
        where (m.`to` in %(nums)s or m.`from` in %(nums)s)
        order by m.creation asc
    """.replace("__FORWARDED__", "m.forwarded" if _has_forwarded_field() else "0"),
        {"nums": (_digits(user_no), "+" + _digits(user_no), user_no)}, as_dict=True)

    for row in rows:
        row.quote = _quote(row.pop("reply_to_message_id"))
    return rows


def _quote(message_id):
    """What a reply points at: the replied-to message in a form the chat can preview."""
    if not message_id:
        return None
    row = frappe.db.get_value(
        "WhatsApp Message",
        {"message_id": message_id},
        ["message", "attach", "content_type", "type", "owner", "profile_name"],
        as_dict=True,
    )
    if not row:
        return None
    is_media = row.content_type not in (None, "", "text") and row.attach
    outgoing = row.type == "Outgoing"
    return {
        "message_id": message_id,
        "content": row.attach if is_media else (row.message or ""),
        "caption": row.message if is_media else None,
        "outgoing": 1 if outgoing else 0,
        "sender": (
            frappe.db.get_value("User", row.owner, "full_name") if outgoing else row.profile_name
        ),
    }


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
def send(content, user, room, user_no, attachment=None, reply_to=None):
    return _send_one(content, user_no, is_file=bool(attachment), reply_to=reply_to)


def _send_one(content, user_no, is_file=False, caption=None, reply_to=None, forwarded=0):
    """Send one free-form message (text, or a file with an optional caption)."""
    if not _window_open(user_no):
        frappe.throw(
            "24 hours have passed since the customer's last message. Please send a template message instead.",
            title="Template required",
        )
    values = {"doctype": "WhatsApp Message", "to": user_no, "type": "Outgoing"}
    if reply_to:
        values.update(is_reply=1, reply_to_message_id=reply_to)
    if forwarded and _has_forwarded_field():
        values["forwarded"] = 1

    content_type = "text"
    if is_file:
        file_type = mimetypes.guess_type(content)[0]
        if file_type in ["image/apng","image/avif","image/gif","image/jpeg","image/png","image/svg","image/webp"]:
            content_type = 'image'
        elif file_type in ["application/pdf", "application/vnd.ms-powerpoint", "application/msword", "application/vnd.ms-excel", "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "application/vnd.openxmlformats-officedocument.presentationml.presentation", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"]:
            content_type = "document"
        elif file_type in ["audio/aac", "audio/mp4", "audio/mpeg", "audio/amr", "audio/ogg"]:
            content_type = 'audio'
        elif file_type in ["video/mp4", "video/3gp"]:
            content_type = "video"
        values.update(attach=content, message=caption or None)
    else:
        values["message"] = content
    values["content_type"] = content_type

    doc = frappe.get_doc(values).save()
    # message_id lets the sender reply to this message without reloading the chat
    return {"name": doc.name, "message_id": doc.message_id}


def _has_forwarded_field():
    return frappe.db.has_column("WhatsApp Message", "forwarded")


def _allowed_contacts():
    from whatsapp_chat.api.contacts import get

    return get(frappe.session.user)


@frappe.whitelist()
def get_forward_targets(exclude_room=None):
    """Chats the user can forward to, with whether a free-form message is allowed now."""
    return [
        {
            "name": c.name,
            "contact_name": c.contact_name,
            "mobile_no": c.mobile_no,
            "window_open": _window_open(c.mobile_no),
        }
        for c in _allowed_contacts()
        if c.name != exclude_room
    ]


@frappe.whitelist()
def forward(rooms, content, caption=None):
    """Send the same message or file to several chats. One failing chat does not stop the rest."""
    if isinstance(rooms, str):
        rooms = json.loads(rooms or "[]")
    if not rooms:
        frappe.throw("Please select at least one chat.")
    is_file = content.startswith(("/files/", "/private/files/"))

    allowed = {c.name: c for c in _allowed_contacts()}
    results = []
    for room in rooms:
        contact = allowed.get(room)
        if not contact:
            results.append({"room": room, "ok": 0, "error": "Not allowed"})
            continue
        frappe.db.savepoint("whatsapp_forward")
        try:
            _send_one(content, contact.mobile_no, is_file=is_file, caption=caption, forwarded=1)
            results.append({"room": room, "name": contact.contact_name, "ok": 1})
        except Exception as e:
            frappe.db.rollback(save_point="whatsapp_forward")
            results.append({
                "room": room,
                "name": contact.contact_name,
                "ok": 0,
                "error": str(e) or "Failed",
            })
    return results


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
            "message_id": doc.message_id,
            "forwarded": doc.get("forwarded") or 0,
            "quote": _quote(doc.reply_to_message_id) if doc.is_reply else None,
        }
        # Show what one user sent to everyone else on this chat
        for assignee in chat_doc.get_assignees() or [None]:
            frappe.publish_realtime(chat_doc.name, out_data, user=assignee, after_commit=True)
    elif doc.attach or doc.content_type not in _MEDIA_TYPES:
        # Media without a file yet is published by media_attached() once it is saved
        _publish_incoming(doc, chat_doc, mobile_no)

    return "ok"


_MEDIA_TYPES = ("image", "document", "audio", "video")


def media_attached(doc, method):
    """Incoming media is inserted first and gets its file on a later save."""
    if (
        doc.flags.in_insert
        or doc.type != "Incoming"
        or doc.content_type not in _MEDIA_TYPES
        or not doc.attach
        or not doc.has_value_changed("attach")
    ):
        return

    original_name = names_in_payload(frappe.local.form_dict).get(doc.message_id)
    if original_name:
        set_file_name(doc.name, doc.attach, original_name)

    digits = _digits(doc.get("from"))
    contact_name = frappe.db.get_value(
        "WhatsApp Contact", filters={"mobile_no": ["in", [digits, "+" + digits, doc.get("from")]]}
    )
    if contact_name:
        _publish_incoming(doc, frappe.get_doc("WhatsApp Contact", contact_name), doc.get("from"))


def _file_name(doc):
    return frappe.db.get_value(
        "File",
        {"attached_to_doctype": "WhatsApp Message", "attached_to_name": doc.name, "file_url": doc.attach},
        "file_name",
    )


def _publish_incoming(doc, chat_doc, mobile_no):
    is_media = doc.content_type in _MEDIA_TYPES and doc.attach
    message_data = {
        "name": doc.name,
        "content": doc.attach if is_media else (doc.message or doc.attach or ''),
        "caption": doc.message if is_media else None,
        "file_name": _file_name(doc) if is_media else None,
        "message_id": doc.message_id,
        "quote": _quote(doc.reply_to_message_id) if doc.is_reply and doc.content_type != "reaction" else None,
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
