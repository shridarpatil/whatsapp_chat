import { create_private_room } from './chat_utils';
import { show_template_dialog } from './chat_template';

export default class ChatAddRoom {
  constructor(opts) {
    this.user = opts.user;
    this.user_email = opts.user_email;
    this.on_created = opts.on_created;
  }

  setup() {
    this.add_room_dialog = new frappe.ui.Dialog({
      title: __('New WhatsApp Message'),
      fields: [
        {
          label: __('Recipient'),
          fieldname: 'contact',
          fieldtype: 'Link',
          options: 'Contact',
          description: __('Select an existing contact, or enter the number below'),
          onchange: () => this.fetch_contact_number(),
        },
        {
          label: __('To'),
          fieldname: 'mobile_no',
          fieldtype: 'Data',
          description: __('Mobile number with country code, e.g. +919876543210'),
          reqd: 1,
        },
        {
          label: __('Contact Name'),
          fieldname: 'contact_name',
          fieldtype: 'Data',
          reqd: 1,
        },
        {
          label: __('Assign To'),
          fieldname: 'users',
          fieldtype: 'Table MultiSelect',
          options: 'WhatsApp Contact User',
          description: __('Users who will handle this chat'),
          reqd: 1,
        },
      ],
      primary_action_label: __('Send Template'),
      primary_action: (values) => this.handle_room_creation(values, true),
      secondary_action_label: __('Only Create Chat'),
      secondary_action: () =>
        this.handle_room_creation(this.add_room_dialog.get_values(), false),
    });
  }

  async fetch_contact_number() {
    const contact = this.add_room_dialog.get_value('contact');
    if (!contact) return;
    const res = await frappe.call({
      method: 'whatsapp_chat.api.contacts.get_contact_number',
      args: { contact: contact },
    });
    const data = res.message || {};
    if (!data.mobile_no) {
      frappe.msgprint(__('This contact has no mobile number.'));
    }
    this.add_room_dialog.set_value('mobile_no', data.mobile_no || '');
    this.add_room_dialog.set_value('contact_name', data.contact_name || '');
  }

  async show() {
    // Table MultiSelect needs the child doctype meta loaded before the dialog is built
    await frappe.model.with_doctype('WhatsApp Contact User');
    if (!this.add_room_dialog) this.setup();
    this.add_room_dialog.show();
    if (!(this.add_room_dialog.get_value('users') || []).length) {
      this.add_room_dialog.set_value('users', [{ user: frappe.session.user }]);
    }
  }

  async handle_room_creation(values, send_template) {
    if (!values || !values.mobile_no || !values.contact_name || !(values.users && values.users.length)) {
      frappe.msgprint(__('Please fill To, Contact Name and Assign To.'));
      return;
    }
    try {
      const room = await create_private_room(
        values.contact_name,
        values.mobile_no,
        values.users.map((r) => r.user)
      );
      this.add_room_dialog.hide();
      this.add_room_dialog.clear();
      if (send_template) {
        // number as stored (with country code)
        const res = await frappe.db.get_value('WhatsApp Contact', room, 'mobile_no');
        show_template_dialog({
          mobile_no: res.message.mobile_no,
          on_sent: () => this.on_created && this.on_created(),
        });
      } else if (this.on_created) {
        this.on_created();
      }
    } catch (error) {
      //pass
    }
  }
}
