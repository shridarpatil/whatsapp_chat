frappe.ui.form.on('WhatsApp Auto Send Settings', {
  setup(frm) {
    frm.set_query('reference_doctype', 'rules', () => ({
      filters: { istable: 0, issingle: 0 },
    }));
    frm.set_query('whatsapp_template', 'rules', (doc, cdt, cdn) => ({
      query: 'whatsapp_chat.api.message.form_template_query',
      filters: { for_doctype: locals[cdt][cdn].reference_doctype },
    }));
    frm.set_query('print_format', 'rules', (doc, cdt, cdn) => ({
      filters: { doc_type: locals[cdt][cdn].reference_doctype, disabled: 0 },
    }));
  },
});

frappe.ui.form.on('WhatsApp Auto Send Rule', {
  reference_doctype(frm, cdt, cdn) {
    // Template and Print Format belong to the DocType, so the old choice no longer applies
    frappe.model.set_value(cdt, cdn, { whatsapp_template: '', print_format: '' });
  },
});
