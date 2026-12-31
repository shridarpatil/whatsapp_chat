"""Send documents under the name the chat shows, not "document.pdf"."""

import re
from urllib.parse import unquote

import frappe
from frappe_whatsapp.frappe_whatsapp.doctype.whatsapp_message.whatsapp_message import (
    WhatsAppMessage,
)

# Added to generated PDFs to keep their public URL unguessable; the chat hides it too
_HASH_SUFFIX = re.compile(r"-[0-9a-f]{20}(?=\.pdf$)", re.IGNORECASE)


class CustomWhatsAppMessage(WhatsAppMessage):
    def notify(self, data):
        for document in _documents(data):
            if self.attach:
                document["filename"] = self._document_name()
        super().notify(data)

    def _document_name(self):
        name = frappe.db.get_value("File", {"file_url": self.attach}, "file_name")
        name = name or unquote(self.attach.split("?")[0].rsplit("/", 1)[-1])
        return _HASH_SUFFIX.sub("", name)


def _documents(data):
    """The document parts of a Meta payload: a free-form file, or a template header."""
    if data.get("type") == "document":
        yield data["document"]
    for component in (data.get("template") or {}).get("components") or []:
        for parameter in component.get("parameters") or []:
            if parameter.get("type") == "document":
                yield parameter["document"]
