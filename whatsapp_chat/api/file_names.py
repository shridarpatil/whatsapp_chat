"""Keep the name the customer gave a document.

frappe_whatsapp saves incoming media under a random name, but the webhook
payload carries the original one. It is stored on the File as `file_name`;
the URL stays as it is.
"""

import json

import frappe


def names_in_payload(data):
    """{message_id: original file name} for the documents in a webhook payload."""
    names = {}
    try:
        entries = data.get("entry") or []
        for entry in entries if isinstance(entries, list) else [entries]:
            for change in entry.get("changes") or []:
                for message in (change.get("value") or {}).get("messages") or []:
                    name = (message.get("document") or {}).get("filename")
                    if name:
                        names[message.get("id")] = name.replace("/", "")[:140]
    except (AttributeError, TypeError):
        pass  # not a message payload
    return names


def set_file_name(message_name, file_url, file_name):
    frappe.db.set_value(
        "File",
        {
            "attached_to_doctype": "WhatsApp Message",
            "attached_to_name": message_name,
            "file_url": file_url,
        },
        "file_name",
        file_name,
        update_modified=False,
    )


def backfill():
    """Name documents received earlier, from the webhook logs still available."""
    names = {}
    for log in frappe.get_all(
        "WhatsApp Notification Log",
        filters={"meta_data": ["like", '%"filename"%']},
        pluck="meta_data",
    ):
        try:
            names.update(names_in_payload(json.loads(log)))
        except ValueError:
            continue

    if not names:
        return
    for message in frappe.get_all(
        "WhatsApp Message",
        filters={"type": "Incoming", "message_id": ["in", list(names)], "attach": ["is", "set"]},
        fields=["name", "message_id", "attach"],
    ):
        set_file_name(message.name, message.attach, names[message.message_id])
