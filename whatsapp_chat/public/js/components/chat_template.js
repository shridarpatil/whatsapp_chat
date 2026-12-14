const MAX_PARAMS = 10;

let templates_cache = null;

async function get_templates() {
  if (!templates_cache) {
    const res = await frappe.call({
      method: 'whatsapp_chat.api.message.get_templates',
    });
    templates_cache = res.message || [];
  }
  return templates_cache;
}

function render_preview(template, values) {
  let text = frappe.utils.escape_html(template.template || '');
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

/**
 * Open a dialog to pick an approved template, fill its parameters and send it.
 * opts: { mobile_no, on_sent }
 */
export async function show_template_dialog(opts) {
  const templates = await get_templates();
  if (!templates.length) {
    frappe.msgprint(__('No approved WhatsApp templates found.'));
    return;
  }
  const by_name = Object.fromEntries(templates.map((t) => [t.name, t]));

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
    title: __('Send Template Message'),
    fields: [
      {
        fieldname: 'to',
        fieldtype: 'Data',
        label: __('To'),
        read_only: 1,
        default: opts.mobile_no,
      },
      {
        fieldname: 'template',
        fieldtype: 'Select',
        label: __('Template'),
        reqd: 1,
        options: [''].concat(templates.map((t) => t.name)).join('\n'),
        onchange: () => on_template_change(),
      },
      ...param_fields,
      { fieldname: 'preview', fieldtype: 'HTML', label: __('Preview') },
    ],
    primary_action_label: __('Send'),
    primary_action: async (values) => {
      const tpl = by_name[values.template];
      const params = [];
      for (let i = 1; i <= tpl.param_count; i++) {
        const v = (values[`param_${i}`] || '').trim();
        if (!v) {
          frappe.msgprint(__('Please fill Parameter {0}', [i]));
          return;
        }
        params.push(v);
      }
      dialog.disable_primary_action();
      try {
        await frappe.call({
          method: 'whatsapp_chat.api.message.send_template',
          args: {
            mobile_no: opts.mobile_no,
            template: tpl.name,
            params: params,
          },
        });
        dialog.hide();
        frappe.show_alert({ message: __('Template sent'), indicator: 'green' });
        if (opts.on_sent) opts.on_sent();
      } catch (e) {
        dialog.enable_primary_action();
      }
    },
  });

  function current_values() {
    const tpl = by_name[dialog.get_value('template')];
    if (!tpl) return [];
    const vals = [];
    for (let i = 1; i <= tpl.param_count; i++) {
      vals.push(dialog.get_value(`param_${i}`) || '');
    }
    return vals;
  }

  function refresh_preview() {
    const tpl = by_name[dialog.get_value('template')];
    dialog.fields_dict.preview.$wrapper.html(
      tpl ? render_preview(tpl, current_values()) : ''
    );
  }

  function on_template_change() {
    const tpl = by_name[dialog.get_value('template')];
    for (let i = 1; i <= MAX_PARAMS; i++) {
      const show = tpl && i <= tpl.param_count;
      dialog.set_df_property(`param_${i}`, 'hidden', show ? 0 : 1);
      dialog.set_df_property(`param_${i}`, 'reqd', show ? 1 : 0);
      if (!show) dialog.set_value(`param_${i}`, '');
    }
    refresh_preview();
  }

  dialog.show();
}
