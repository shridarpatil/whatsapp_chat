const MAX_PARAMS = 10;
const registered_doctypes = new Set();

function render_preview(template_body, values) {
  let text = frappe.utils.escape_html(template_body || '');
  for (let i = 1; i <= MAX_PARAMS; i++) {
    const val = values[i - 1];
    text = text.replace(
      new RegExp(`\\{\\{\\s*${i}\\s*\\}\\}`, 'g'),
      val ? frappe.utils.escape_html(val) : `{{${i}}}`
    );
  }
  return `<div class="wa-template-preview"
    style="white-space:pre-wrap;background:var(--control-bg);padding:10px;border-radius:8px;">${text}</div>`;
}

function get_print_format_options(doctype) {
  const formats = frappe.meta.get_print_formats(doctype) || [];
  if (!formats.includes('Standard')) {
    formats.unshift('Standard');
  }
  return formats;
}

function open_send_whatsapp_dialog(frm) {
  let current_template = null;
  const print_formats = get_print_format_options(frm.doc.doctype);
  const default_pf = frm.meta.default_print_format || 'Standard';

  const param_fields = [];
  for (let i = 1; i <= MAX_PARAMS; i++) {
    param_fields.push({
      fieldname: `param_${i}`,
      fieldtype: 'Data',
      label: __('Parameter {0}', [i]),
      hidden: 1,
      onchange: () => refresh_preview(),
    });
  }

  const dialog = new frappe.ui.Dialog({
    title: __('Send To Whatsapp'),
    fields: [
      {
        label: __('Select Template'),
        fieldname: 'template',
        fieldtype: 'Link',
        options: 'WhatsApp Templates',
        reqd: 1,
        get_query: () => ({
          query: 'whatsapp_chat.api.message.form_template_query',
          filters: { for_doctype: frm.doc.doctype },
        }),
        onchange: () => on_template_change(),
      },
      {
        label: __('Attach Document PDF'),
        fieldname: 'attach_pdf',
        fieldtype: 'Check',
        default: 1,
        hidden: 1,
        onchange: () => {
          const show_pf =
            current_template &&
            current_template.header_type === 'DOCUMENT' &&
            dialog.get_value('attach_pdf');
          dialog.set_df_property('print_format', 'hidden', show_pf ? 0 : 1);
        },
      },
      {
        label: __('Print Format'),
        fieldname: 'print_format',
        fieldtype: 'Select',
        options: print_formats.join('\n'),
        default: print_formats.includes(default_pf) ? default_pf : 'Standard',
        hidden: 1,
      },
      ...param_fields,
      {
        label: __('Preview'),
        fieldname: 'preview',
        fieldtype: 'HTML',
        hidden: 1,
      },
      {
        label: __('Send to'),
        fieldname: 'contact',
        fieldtype: 'Link',
        options: 'Contact',
        onchange: () => {
          const contact_name = dialog.get_value('contact');
          if (!contact_name) {
            dialog.set_value('mobile_no', '');
            return;
          }
          frappe.call({
            method: 'frappe.client.get_value',
            args: {
              doctype: 'Contact',
              filters: { name: contact_name },
              fieldname: ['mobile_no'],
            },
            callback: (r) => {
              if (r.message && r.message.mobile_no) {
                dialog.set_value('mobile_no', r.message.mobile_no);
              } else {
                dialog.set_value('mobile_no', '');
                frappe.msgprint(__('Mobile number not found for the selected contact.'));
              }
            },
          });
        },
      },
      {
        label: __('Mobile no'),
        fieldname: 'mobile_no',
        fieldtype: 'Data',
        reqd: 1,
      },
    ],
    primary_action_label: __('Send'),
    no_submit_on_enter: true,
    primary_action: async (values) => {
      const params = [];
      const param_count = current_template ? current_template.param_count : 0;
      for (let i = 1; i <= param_count; i++) {
        const val = (values[`param_${i}`] || '').trim();
        if (!val) {
          frappe.msgprint(__('Please fill Parameter {0}', [i]));
          return;
        }
        params.push(val);
      }

      dialog.disable_primary_action();
      try {
        await frappe.call({
          method: 'whatsapp_chat.api.message.send_form_template',
          args: {
            to: values.mobile_no,
            reference_doctype: frm.doc.doctype,
            reference_name: frm.doc.name,
            template: values.template,
            params,
            print_format: values.print_format || 'Standard',
            attach_pdf: values.attach_pdf ? 1 : 0,
          },
          freeze: true,
        });

        frappe.call({
          method: 'frappe.desk.form.utils.add_comment',
          args: {
            reference_doctype: frm.doc.doctype,
            reference_name: frm.doc.name,
            content: `To : ${values.mobile_no}\n\nWhatsapp Template: ${values.template}`,
            comment_by: frappe.session.user_fullname,
            comment_email: frappe.session.user,
          },
        });

        frappe.msgprint(__('Successfully Sent to: {0}', [values.mobile_no]));
        dialog.hide();
      } catch (e) {
        dialog.enable_primary_action();
      }
    },
  });

  function current_values() {
    if (!current_template) return [];
    const vals = [];
    for (let i = 1; i <= current_template.param_count; i++) {
      vals.push(dialog.get_value(`param_${i}`) || '');
    }
    return vals;
  }

  function refresh_preview() {
    if (!current_template) {
      dialog.set_df_property('preview', 'hidden', 1);
      dialog.fields_dict.preview.$wrapper.html('');
      return;
    }
    dialog.set_df_property('preview', 'hidden', 0);
    dialog.fields_dict.preview.$wrapper.html(
      render_preview(current_template.template, current_values())
    );
  }

  async function on_template_change() {
    const template_name = dialog.get_value('template');
    if (!template_name) {
      current_template = null;
      dialog.set_df_property('attach_pdf', 'hidden', 1);
      dialog.set_df_property('print_format', 'hidden', 1);
      for (let i = 1; i <= MAX_PARAMS; i++) {
        dialog.set_df_property(`param_${i}`, 'hidden', 1);
      }
      refresh_preview();
      return;
    }

    const res = await frappe.call({
      method: 'whatsapp_chat.api.message.get_form_template_details',
      args: {
        template: template_name,
        reference_doctype: frm.doc.doctype,
        reference_name: frm.doc.name,
      },
    });
    current_template = res.message || null;
    if (!current_template) return;

    const is_doc = current_template.header_type === 'DOCUMENT';
    dialog.set_df_property('attach_pdf', 'hidden', is_doc ? 0 : 1);
    if (is_doc) {
      const formats =
        current_template.print_formats && current_template.print_formats.length
          ? current_template.print_formats
          : get_print_format_options(frm.doc.doctype);
      const pf_field = dialog.fields_dict.print_format;
      if (pf_field) {
        pf_field.df.options = formats;
        if (pf_field.$input) {
          pf_field.$input.empty().add_options(formats);
        }
      }
      dialog.set_value('print_format', formats[0] || 'Standard');
    }
    dialog.set_df_property(
      'print_format',
      'hidden',
      is_doc && dialog.get_value('attach_pdf') ? 0 : 1
    );

    const defaults = current_template.default_params || [];
    for (let i = 1; i <= MAX_PARAMS; i++) {
      const show = i <= current_template.param_count;
      dialog.set_df_property(`param_${i}`, 'hidden', show ? 0 : 1);
      dialog.set_value(`param_${i}`, show ? defaults[i - 1] || '' : '');
    }
    refresh_preview();
  }

  dialog.show();
}

function apply_menu_override(frm) {
  if (!frm || !frm.page || frm.is_new()) return;
  const label = __('Send To Whatsapp');
  const $existing = frm.page.is_in_group_button_dropdown(
    frm.page.menu,
    'li > a.grey-link > span',
    label
  );
  if ($existing && $existing.closest('li').attr('data-wa-chat-override') === '1') {
    return;
  }
  if ($existing) {
    $existing.closest('li').remove();
  }
  const $item = frm.page.add_menu_item(label, () => {
    open_send_whatsapp_dialog(frm);
  });
  if ($item) {
    $item.closest('li').attr('data-wa-chat-override', '1');
  }
}

function attach_send_whatsapp_override(doctype) {
  if (!doctype || registered_doctypes.has(doctype)) return;
  registered_doctypes.add(doctype);

  frappe.ui.form.on(doctype, {
    refresh(frm) {
      apply_menu_override(frm);
    },
  });
}

export function init_form_send_whatsapp() {
  $(document).on('app_ready', () => {
    if (!('desk' in frappe)) return;

    const route = frappe.get_route();
    if (route && route[0] === 'Form' && route[1]) {
      attach_send_whatsapp_override(route[1]);
      if (window.cur_frm && cur_frm.doctype === route[1]) {
        apply_menu_override(cur_frm);
      }
    }

    frappe.router.on('change', () => {
      const next_route = frappe.get_route();
      if (next_route && next_route[0] === 'Form' && next_route[1]) {
        attach_send_whatsapp_override(next_route[1]);
      }
    });
  });
}
