import { is_file_url, is_image, get_file_href } from './chat_utils';

// Dialog to send one message or file to several other chats
export async function show_forward_dialog({ content, caption, exclude_room }) {
  const res = await frappe.call({
    method: 'whatsapp_chat.api.message.get_forward_targets',
    args: { exclude_room: exclude_room },
  });
  const targets = res.message || [];
  const selected = new Set();

  const dialog = new frappe.ui.Dialog({
    title: __('Forward to'),
    fields: [{ fieldtype: 'HTML', fieldname: 'body' }],
    primary_action_label: __('Forward'),
    primary_action: () => {
      if (!selected.size) {
        frappe.show_alert({ message: __('Select at least one chat'), indicator: 'orange' });
        return;
      }
      const names = targets
        .filter((t) => selected.has(t.name))
        .map((t) => frappe.utils.escape_html(t.contact_name));
      frappe.confirm(
        __('Forward this message to {0}?', [`<b>${names.join(', ')}</b>`]),
        () => forward(dialog, [...selected], content, caption)
      );
    },
  });

  const $body = $(`
    <div class='forward-dialog'>
      <div class='forward-preview'></div>
      <input type='search' class='form-control forward-search'
        placeholder='${__('Search conversation')}'>
      <div class='forward-target-list'></div>
    </div>
  `);

  const $preview = $body.find('.forward-preview');
  if (is_file_url(content) && is_image(content)) {
    $preview.append($('<img>').attr('src', get_file_href(content)));
  } else if (is_file_url(content)) {
    $preview.text('📄 ' + content.substring(content.lastIndexOf('/') + 1));
  } else {
    $preview.text(content);
  }
  if (caption) $preview.append($('<div class="forward-caption">').text(caption));

  const $list = $body.find('.forward-target-list');
  if (!targets.length) {
    $list.text(__('No other chats'));
  }
  targets.forEach((t) => {
    const $row = $(`
      <label class='forward-target'>
        <input type='checkbox'>
        <span class='forward-target-name'></span>
        <span class='forward-target-note text-muted'></span>
      </label>
    `);
    $row.find('.forward-target-name').text(t.contact_name || t.mobile_no);
    if (t.window_open) {
      $row.find('input').on('change', function () {
        this.checked ? selected.add(t.name) : selected.delete(t.name);
      });
    } else {
      $row.addClass('disabled').find('input').prop('disabled', true);
      $row.find('.forward-target-note').text(__('Template needed'));
    }
    $row.data('search', `${t.contact_name} ${t.mobile_no}`.toLowerCase());
    $list.append($row);
  });

  $body.find('.forward-search').on('input', function () {
    const q = this.value.trim().toLowerCase();
    $list.children().each(function () {
      $(this).toggle(!q || $(this).data('search').includes(q));
    });
  });

  dialog.fields_dict.body.$wrapper.append($body);
  dialog.show();
}

async function forward(dialog, rooms, content, caption) {
  dialog.disable_primary_action();
  try {
    const res = await frappe.call({
      method: 'whatsapp_chat.api.message.forward',
      args: { rooms: rooms, content: content, caption: caption },
    });
    const results = res.message || [];
    const failed = results.filter((r) => !r.ok);
    const sent = results.length - failed.length;
    if (sent) {
      frappe.show_alert({
        message: __('Forwarded to {0} chat(s)', [sent]),
        indicator: 'green',
      });
    }
    if (failed.length) {
      frappe.msgprint({
        title: __('Not forwarded'),
        indicator: 'red',
        message: failed
          .map((r) => `<b>${frappe.utils.escape_html(r.name || r.room)}</b>: ${frappe.utils.escape_html(r.error || '')}`)
          .join('<br>'),
      });
    }
    dialog.hide();
  } catch (e) {
    dialog.enable_primary_action();
  }
}
