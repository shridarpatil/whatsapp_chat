import {
  get_time,
  scroll_to_bottom,
  get_messages,
  get_date_from_now,
  is_date_change,
  send_message,
  set_typing,
  is_image,
  is_file_url,
  get_file_href,
  show_file_viewer,
  get_avatar_html,
  mark_message_read,
  get_session_status,
} from './chat_utils';
import { show_template_dialog } from './chat_template';
import { show_forward_dialog } from './chat_forward';

export default class ChatSpace {
  constructor(opts) {
    this.chat_list = opts.chat_list;
    this.$wrapper = opts.$wrapper;
    this.profile = opts.profile;
    this.file = null;
    this.setup();
  }

  setup() {
    this.$chat_space = $(document.createElement('div'));
    this.typing = false;
    this.$chat_space.addClass('chat-space');
    this.setup_header();
    this.fetch_and_setup_messages();
    this.setup_socketio();
  }

  setup_header() {
    this.avatar_html = get_avatar_html(
      this.profile.room_type,
      this.profile.opposite_person_email,
      this.profile.room_name
    );
    const header_html = `
			<div class='chat-header'>
				${
          this.profile.is_admin === true
            ? `<span class='chat-back-button' title='${__('Go Back')}' >
								${frappe.utils.icon('left')}
							</span>`
            : ``
        }
				${this.avatar_html}
				<div class='chat-profile-info'>
					<div class='chat-profile-name'>
					${__(this.profile.room_name)}
					<div class='online-circle'></div>
					</div>
					<div class='chat-profile-status'>${__('Typing...')}</div>
				</div>
				<span class='chat-assign-button' title='${__('Assign chat to users')}'
					style='margin-left:auto;cursor:pointer;'>
					${frappe.utils.icon('users', 'md')}
				</span>
			</div>
		`;
    this.$chat_space.append(header_html);
  }

  async fetch_and_setup_messages() {
    try {
      const res = await get_messages(
        this.profile.room,
        this.profile.user_email
      );
      this.setup_messages(res);
      const status = await get_session_status(this.profile.user_email);
      this.window_open = !!status.window_open;
      this.setup_actions();
      this.render();

      // Mark messages as read when viewing the chat
      // This will also send read receipts to WhatsApp if enabled in settings
      mark_message_read(this.profile.room);
    } catch (error) {
      frappe.msgprint({
        title: __('Error'),
        message: __('Something went wrong. Please refresh and try again.'),
      });
    }
  }

  setup_messages(messages_list) {
    this.$chat_space_container = $(document.createElement('div'));
    this.$chat_space_container.addClass('chat-space-container');

    this.make_messages_html(messages_list);

    this.$chat_space_container.html(this.message_html);
    this.$chat_space.append(this.$chat_space_container);
  }

  make_messages_html(messages_list) {
    this.prevMessage = {};
    this.message_html = ``;
    if (this.profile.message) {
      messages_list.push(this.profile.message);
      send_message(
        this.profile.message.content,
        this.profile.user,
        this.profile.room,
        this.profile.user_email
      );
    }
    messages_list.forEach((element) => {
      const date_line_html = this.make_date_line_html(element.creation);
      this.message_html += date_line_html;

      let message_type = 'sender';

      if (element.sender_user_no === this.profile.user_email) {
        message_type = 'recipient';
      } else if (this.profile.room_type === 'Guest') {
        if (this.profile.is_admin === true && element.sender !== 'Guest') {
          message_type = 'recipient';
        }
      }
      this.message_html += this.make_message(
        element.content,
        get_time(element.creation),
        message_type,
        element.sender,
        element.caption,
        element.sent_by
          ? {
              user: element.sent_by,
              name: element.sent_by_name,
              image: element.sent_by_image,
            }
          : null,
        element.file_name,
        {
          message_id: element.message_id,
          quote: element.quote,
          forwarded: element.forwarded,
        }
      ).prop('outerHTML');

      this.prevMessage = element;
    });
  }

  make_date_line_html(dateObj) {
    let result = `
			<div class='date-line'>
				<span>
					${__(get_date_from_now(dateObj, 'space'))}
				</span>
			</div>
		`;
    if ($.isEmptyObject(this.prevMessage)) {
      return result;
    } else if (is_date_change(dateObj, this.prevMessage.creation)) {
      return result;
    } else {
      return '';
    }
  }

  setup_actions() {
    if (!this.$reply_bar) {
      this.$reply_bar = $(`
        <div class='chat-reply-bar' style='display: none;'>
          <div class='reply-bar-content'>
            <div class='reply-bar-sender'></div>
            <div class='reply-bar-text'></div>
          </div>
          <span class='reply-bar-close' title='${__('Cancel reply')}'>&times;</span>
        </div>
      `);
      this.$chat_space.append(this.$reply_bar);
    }
    this.$chat_actions = $(document.createElement('div'));
    this.$chat_actions.addClass('chat-space-actions');
    if (!this.window_open) {
      this.$chat_actions.addClass('chat-window-closed').html(`
        <div class='chat-window-closed-info'>
          ${__('24 hours have passed since the last customer message. You can only send a template message now.')}
        </div>
        <button class='btn btn-primary btn-sm send-template-button'>
          ${__('Send Template')}
        </button>
      `);
      this.$chat_space.addClass('window-closed').append(this.$chat_actions);
      return;
    }
    const chat_actions_html = `
			<span class='open-attach-items'>
				${frappe.utils.icon('attachment', 'lg')}
			</span>
			<input type='file' id='chat-file-uploader'
				accept='image/*, application/pdf, .doc, .docx'
				style='display: none;'
			>
			<input class='form-control type-message'
				type='search'
				placeholder='${__('Type message')}'
			>
			<div>
				<span class='message-send-button'>
					<svg xmlns="http://www.w3.org/2000/svg" width="1.1rem" height="1.1rem" viewBox="0 0 24 24">
						<path d="M24 0l-6 22-8.129-7.239 7.802-8.234-10.458 7.227-7.215-1.754 24-12zm-15 16.668v7.332l3.258-4.431-3.258-2.901z"/>
					</svg>
				</span>
			</div>
		`;
    this.$chat_actions.html(chat_actions_html);
    this.$chat_space.append(this.$chat_actions);
  }

  async handle_upload_file(file) {
    const dataurl = await frappe.dom.file_to_base64(file.file_obj);
    file.dataurl = dataurl;
    file.name = file.file_obj.name;
    return this.upload_file(file);
  }

  upload_file(file) {
    const me = this;
    return new Promise((resolve, reject) => {
      let xhr = new XMLHttpRequest();

      xhr.upload.addEventListener('load', () => {
        resolve();
      });

      xhr.addEventListener('error', () => {
        reject(frappe.throw(__('Internal Server Error')));
      });
      xhr.onreadystatechange = () => {
        if (xhr.readyState == XMLHttpRequest.DONE) {
          if (xhr.status === 200) {
            let r = null;
            let file_doc = null;
            try {
              r = JSON.parse(xhr.responseText);
              if (r.message.doctype === 'File') {
                file_doc = r.message;
              }
            } catch (e) {
              r = xhr.responseText;
            }
            try {
              if (file_doc === null) {
                reject(frappe.throw(__('File upload failed!')));
              }
              me.handle_send_message(file_doc.file_url);
            } catch (error) {
              //pass
            }
          } else {
            try {
              const error = JSON.parse(xhr.responseText);
              const messages = JSON.parse(error._server_messages);
              const errorObj = JSON.parse(messages[0]);
              reject(frappe.throw(__(errorObj.message)));
            } catch (e) {
              // pass
            }
          }
        }
      };

      xhr.open('POST', '/api/method/upload_file', true);
      xhr.setRequestHeader('Accept', 'application/json');
      xhr.setRequestHeader('X-Frappe-CSRF-Token', frappe.csrf_token);

      let form_data = new FormData();

      form_data.append('file', file.file_obj, file.name);
      form_data.append('is_private', +false);

      form_data.append('doctype', 'WhatsApp Contact');
      form_data.append('docname', this.profile.room);
      form_data.append('optimize', +true);
      xhr.send(form_data);
    });
  }

  setup_events() {
    const me = this;

    //Timeout function
    me.typing_timeout = () => {
      me.typing = false;
    };

    $('.chat-back-button').on('click', function () {
      me.chat_list.render_messages();
      me.chat_list.render();
    });

    $('.chat-assign-button').on('click', () => me.show_assign_dialog());
    this.setup_reply_events();

    this.$chat_space
      .off('click.viewer')
      .on('click.viewer', '.chat-image', function () {
        show_file_viewer(decodeURIComponent($(this).attr('src')));
      })
      .on('click.viewer', '.chat-file-open.is-pdf', function (e) {
        e.preventDefault();
        show_file_viewer(
          decodeURIComponent($(this).attr('href')),
          $(this).attr('title')
        );
      });

    $('.send-template-button').on('click', function () {
      show_template_dialog({
        mobile_no: me.profile.user_email,
        on_sent: () => {
          me.destroy_socket_events();
          me.chat_list.render_messages();
          me.chat_list.render();
          setTimeout(() => {
            const room = me.chat_list.chat_rooms.find((r) => r[0] === me.profile.room);
            if (room) room[1].$chat_room.click();
          }, 300);
        },
      });
    });

    $('.open-attach-items').on('click', function () {
      $('#chat-file-uploader').click();
    });

    $('#chat-file-uploader').on('change', function () {
      if (this.files.length > 0) {
        me.file = {};
        me.file.file_obj = this.files[0];
        me.handle_upload_file(me.file);
        me.file = null;
      }
    });

    $('.message-send-button').on('click', function () {
      me.handle_send_message();
    });

    $('.type-message').keydown(function (e) {
      if (e.which === 13) {
        me.handle_send_message();
      }
    });
  }

  async show_assign_dialog() {
    const me = this;
    // Table MultiSelect needs the child doctype meta; it is only preloaded when a
    // WhatsApp Contact form was opened earlier in this session
    await frappe.model.with_doctype('WhatsApp Contact User');
    const res = await frappe.call({
      method: 'whatsapp_chat.api.contacts.get_assignees',
      args: { room: this.profile.room },
    });
    const dialog = new frappe.ui.Dialog({
      title: __('Assign Chat'),
      fields: [
        {
          fieldname: 'users',
          fieldtype: 'Table MultiSelect',
          options: 'WhatsApp Contact User',
          label: __('Assigned Users'),
          description: __('These users can see and reply to this chat'),
          reqd: 1,
          default: (res.message || []).map((u) => ({ user: u })),
        },
      ],
      primary_action_label: __('Save'),
      primary_action: async (values) => {
        const users = (values.users || []).map((r) => r.user);
        await frappe.call({
          method: 'whatsapp_chat.api.contacts.assign',
          args: { room: me.profile.room, users: users },
        });
        dialog.hide();
        frappe.show_alert({ message: __('Chat assigned'), indicator: 'green' });
        // If current user was removed, chat disappears from their list
        if (me.chat_list && !users.includes(frappe.session.user)) {
          me.destroy_socket_events();
          me.chat_list.reload_rooms();
        }
      },
    });
    dialog.show();
    dialog.set_value('users', (res.message || []).map((u) => ({ user: u })));
  }

  setup_socketio() {
    const me = this;
    // Track received message IDs to prevent duplicates
    this.received_message_ids = new Set();

    // Listen for room-specific messages
    this.room_handler = function (res) {
      me.handle_incoming_message(res);
    };
    frappe.realtime.on(this.profile.room, this.room_handler);

    // Also listen for latest_chat_updates and filter by room
    this.updates_handler = function (res) {
      if (res.room === me.profile.room) {
        me.handle_incoming_message(res);
      }
    };
    frappe.realtime.on('latest_chat_updates', this.updates_handler);
  }

  handle_outgoing_message(res) {
    // Message sent by another agent on this chat
    if (res.sent_by === frappe.session.user) return;
    const msg_id = res.name || `${res.content}-${res.creation}-${res.sent_by}`;
    if (this.received_message_ids.has(msg_id)) return;
    this.received_message_ids.add(msg_id);
    this.$chat_space_container.append(
      this.make_message(
        res.content,
        get_time(res.creation),
        'recipient',
        res.sent_by_name,
        res.caption,
        { user: res.sent_by, name: res.sent_by_name, image: res.sent_by_image },
        null,
        { message_id: res.message_id, quote: res.quote, forwarded: res.forwarded }
      )
    );
    scroll_to_bottom(this.$chat_space_container);
  }

  handle_incoming_message(res) {
    if (res.outgoing) {
      return this.handle_outgoing_message(res);
    }
    // Create a unique ID for the message to prevent duplicates
    const msg_id = res.name || `${res.content}-${res.creation}-${res.sender_user_no}`;

    // Skip if we've already processed this message
    if (this.received_message_ids.has(msg_id)) {
      return;
    }
    this.received_message_ids.add(msg_id);

    // Display the message
    this.receive_message(res, get_time(res.creation));

    // A customer message re-opens the 24h window: swap template bar for the input
    if (!this.window_open) {
      this.window_open = true;
      this.$chat_space.removeClass('window-closed');
      if (this.$chat_actions) this.$chat_actions.remove();
      this.setup_actions();
    }

    // Mark as read since chat is open and user is viewing it
    mark_message_read(this.profile.room);
  }

  destroy_socket_events() {
    // Remove only our own handlers (chat list also listens to latest_chat_updates)
    frappe.realtime.off(this.profile.room, this.room_handler);
    frappe.realtime.off('latest_chat_updates', this.updates_handler);
  }

  get_typing_changes(res) {
    if (res.user != this.profile.user_email) {
      if (
        (this.profile.is_admin === true && res.is_guest === 'true') ||
        this.profile.is_admin === false ||
        this.profile.room_type === 'Group' ||
        this.profile.room_type === 'Direct'
      ) {
        if (res.is_typing === 'false') {
          $('.chat-profile-status').css('visibility', 'hidden');
        } else {
          $('.chat-profile-status').css('visibility', 'visible');
          const timeout = setTimeout(() => {
            $('.chat-profile-status').css('visibility', 'hidden');
          }, 3000);
        }
      }
    }
  }

  make_file_card(url, file_name) {
    const extension = file_name.includes('.')
      ? file_name.split('.').pop()
      : '';
    const is_pdf = extension.toLowerCase() === 'pdf';
    // PDFs we generate carry a random suffix that means nothing to the reader
    const title = file_name.replace(/-[0-9a-f]{20}(?=\.pdf$)/i, '');
    const href = get_file_href(url);

    const $card = $(`
      <div class='chat-file-card'>
        <a class='chat-file-open' target='_blank'>
          <span class='chat-file-badge'></span>
          <span class='chat-file-name'></span>
        </a>
        <a class='chat-file-download' title='${__('Download')}'>
          ${frappe.utils.icon('download', 'sm')}
        </a>
      </div>
    `);
    $card.find('.chat-file-open').attr({ href: href, title: title })
      .toggleClass('is-pdf', is_pdf);
    $card.find('.chat-file-badge')
      .text(extension.length <= 4 && extension ? extension.toUpperCase() : 'FILE')
      .toggleClass('is-pdf', is_pdf);
    $card.find('.chat-file-name').text(title);
    $card.find('.chat-file-download').attr({ href: href, download: title });
    return $card;
  }

  make_message(content, time, type, name, caption, sender, original_name, meta) {
    meta = meta || {};
    const message_class =
      type === 'recipient' ? 'recipient-message' : 'sender-message';
    const $recipient_element = $(document.createElement('div')).addClass(
      message_class
    );
    const $message_element = $(document.createElement('div')).addClass(
      'message-bubble'
    );

    const $name_element = $(document.createElement('div'))
      .addClass('message-name')
      .text(name);

    const n = content.lastIndexOf('/');
    const file_name = content.substring(n + 1) || '';
    let $sanitized_content;

    if (is_file_url(content) && file_name !== '') {
      let $url;
      if (is_image(file_name)) {
        $url = $(document.createElement('img'));
        $url.attr({ src: get_file_href(content) }).addClass('img-responsive chat-image');
        $message_element.css({ padding: '0px', background: 'inherit' });
        $name_element.css({
          color: 'var(--text-muted)',
          'padding-bottom': 'var(--padding-xs)',
        });
      } else {
        $url = this.make_file_card(content, original_name || file_name);
        $message_element.css({ padding: '4px' });
      }
      $sanitized_content = $url;
    } else {
      $sanitized_content = __($('<div>').text(content).html());
    }

    if (type === 'sender' && this.profile.room_type === 'Group') {
      $message_element.append($name_element);
    }
    if (meta.forwarded) {
      $message_element.append(
        `<div class='message-forwarded'>${frappe.utils.icon('forward', 'xs')} ${__('Forwarded')}</div>`
      );
    }
    if (meta.quote) {
      $message_element.append(this.make_quote(meta.quote));
    }
    $message_element.append($sanitized_content);

    // Add caption below image/media if present
    if (caption) {
      const $caption_element = $(document.createElement('div'))
        .addClass('message-caption')
        .css({
          'padding': 'var(--padding-sm)',
          'font-size': 'var(--text-sm)',
          'color': type === 'sender' ? 'var(--white)' : 'var(--text-color)',
          'background': type === 'sender' ? 'var(--primary-color)' : 'var(--control-bg)',
          'border-radius': '0 0 13px 13px',
        })
        .text(caption);
      $message_element.append($caption_element);
    }

    if (type === 'recipient' && sender) {
      // Agent avatar (image, or initials like "RR") on the right of the bubble
      const $row = $(document.createElement('div')).addClass('bubble-row');
      const $avatar = $(
        frappe.get_avatar(
          'avatar-small',
          sender.name || sender.user,
          sender.image
        )
      ).addClass('bubble-avatar').attr('title', sender.name || sender.user);
      $row.append($message_element).append($avatar);
      $recipient_element.append($row);
      $recipient_element.append(
        `<div class='message-time with-avatar'>${__(time)}</div>`
      );
    } else {
      $recipient_element.append($message_element);
      $recipient_element.append(`<div class='message-time'>${__(time)}</div>`);
    }

    this.register_forward($recipient_element, content, caption);
    this.register_reply($recipient_element, meta.message_id, {
      name: type === 'recipient' ? __('You') : this.profile.room_name,
      content: content,
      caption: caption,
    });

    return $recipient_element;
  }

  // Makes a message repliable. Needs WhatsApp's message id, which a message
  // we just sent only gets once the server has answered.
  register_reply($element, message_id, info) {
    if (!message_id) return;
    this.reply_map = this.reply_map || {};
    this.reply_map[message_id] = { ...info, message_id: message_id };
    $element.attr('data-message-id', message_id).addClass('can-reply');
    if (!$element.find('.message-reply-button').length) {
      this.get_actions($element).prepend(
        `<span class='message-reply-button' title='${__('Reply')}'>
          ${frappe.utils.icon('reply', 'sm')}
        </span>`
      );
    }
  }

  // Forwarding works for any message that has something to send
  register_forward($element, content, caption) {
    if (!content) return;
    $element
      .attr({ 'data-fwd-content': content, 'data-fwd-caption': caption || '' })
      .addClass('has-actions');
    this.get_actions($element).append(
      `<span class='message-forward-button' title='${__('Forward')}'>
        ${frappe.utils.icon('forward', 'sm')}
      </span>`
    );
  }

  get_actions($element) {
    let $actions = $element.find('.message-actions').first();
    if (!$actions.length) {
      $actions = $(`<span class='message-actions'></span>`);
      $element.find('.message-bubble').first().append($actions);
    }
    return $actions;
  }

  get_reply(el) {
    const id = $(el).closest('[data-message-id]').attr('data-message-id');
    return this.reply_map && this.reply_map[id];
  }

  // "📷 Photo" / "📄 file.pdf" / the text itself
  get_preview_text(content, caption) {
    if (is_file_url(content)) {
      const name = content.substring(content.lastIndexOf('/') + 1);
      if (is_image(name)) return '📷 ' + (caption || __('Photo'));
      return '📄 ' + (caption || name.replace(/-[0-9a-f]{20}(?=\.pdf$)/i, ''));
    }
    return content || '';
  }

  make_quote(quote) {
    const $quote = $(`
      <div class='message-quote'>
        <div class='message-quote-sender'></div>
        <div class='message-quote-text'></div>
      </div>
    `);
    $quote
      .find('.message-quote-sender')
      .text(quote.outgoing ? quote.sender || __('You') : quote.sender || this.profile.room_name);
    $quote
      .find('.message-quote-text')
      .text(this.get_preview_text(quote.content, quote.caption));
    $quote.attr('data-quote-id', quote.message_id || '');
    return $quote;
  }

  start_reply(reply) {
    if (!reply || !reply.message_id || !this.window_open) return;
    this.reply_to = reply;
    this.$chat_space.addClass('replying');
    this.$reply_bar.find('.reply-bar-sender').text(reply.name);
    this.$reply_bar
      .find('.reply-bar-text')
      .text(this.get_preview_text(reply.content, reply.caption));
    this.$reply_bar.show();
    $('.type-message').focus();
  }

  cancel_reply() {
    this.reply_to = null;
    this.$chat_space.removeClass('replying');
    if (this.$reply_bar) this.$reply_bar.hide();
  }

  jump_to_message(message_id) {
    const $target = this.$chat_space_container
      .find('[data-message-id]')
      .filter((i, el) => $(el).attr('data-message-id') === message_id)
      .first();
    if (!$target.length) return;
    const container = this.$chat_space_container;
    container.animate(
      { scrollTop: container.scrollTop() + $target.position().top - 60 },
      250
    );
    const $bubble = $target.find('.message-bubble').first();
    $bubble.addClass('message-highlight');
    setTimeout(() => $bubble.removeClass('message-highlight'), 1500);
  }

  setup_reply_events() {
    const me = this;
    const $container = this.$chat_space_container;

    // Desktop: button on hover. Mobile: tap a message to show it.
    $container.on('click', '.message-reply-button', function () {
      me.start_reply(me.get_reply(this));
      $container.find('.show-reply').removeClass('show-reply');
    });

    $container.on('click', '.message-quote', function () {
      me.jump_to_message($(this).attr('data-quote-id'));
    });

    $container.on('click', '.message-forward-button', function () {
      const $message = $(this).closest('[data-fwd-content]');
      $container.find('.show-reply').removeClass('show-reply');
      show_forward_dialog({
        content: $message.attr('data-fwd-content'),
        caption: $message.attr('data-fwd-caption') || null,
        exclude_room: me.profile.room,
      });
    });

    $container.on('click', '.has-actions', function (e) {
      if (!window.matchMedia('(hover: none)').matches) return;
      if ($(e.target).closest('a, img, .chat-file-card, .message-quote, .message-actions').length) return;
      const open = $(this).hasClass('show-reply');
      $container.find('.show-reply').removeClass('show-reply');
      if (!open) $(this).addClass('show-reply');
    });

    // Swipe right on a message to reply
    const THRESHOLD = 60;
    let touch = null;
    $container.on('touchstart', '.can-reply', function (e) {
      const t = e.originalEvent.touches[0];
      touch = { el: $(this), x: t.clientX, y: t.clientY, dx: 0, locked: null };
    });
    $container.on('touchmove', '.can-reply', function (e) {
      if (!touch) return;
      const t = e.originalEvent.touches[0];
      const dx = t.clientX - touch.x;
      const dy = t.clientY - touch.y;
      if (touch.locked === null && (Math.abs(dx) > 8 || Math.abs(dy) > 8)) {
        touch.locked = Math.abs(dx) > Math.abs(dy) && dx > 0 ? 'x' : 'y';
      }
      if (touch.locked !== 'x') return;
      touch.dx = Math.min(dx, THRESHOLD + 20);
      touch.el.css({ transform: `translateX(${touch.dx}px)`, transition: 'none' });
      touch.el.toggleClass('swipe-ready', touch.dx >= THRESHOLD);
    });
    const end = () => {
      if (!touch) return;
      const { el, dx, locked } = touch;
      touch = null;
      el.css({ transform: '', transition: 'transform 0.15s' }).removeClass('swipe-ready');
      if (locked === 'x' && dx >= THRESHOLD) {
        if (navigator.vibrate) navigator.vibrate(15);
        me.start_reply(me.get_reply(el));
      }
    };
    $container.on('touchend touchcancel', '.can-reply', end);

    this.$reply_bar.find('.reply-bar-close').on('click', () => this.cancel_reply());
    this.$chat_space.on('keydown', (e) => {
      if (e.key === 'Escape' && this.reply_to) {
        e.stopPropagation();
        this.cancel_reply();
      }
    });
  }

  handle_send_message(attachment) {
    const $type_message = $('.type-message');
    let content = null;

    if (attachment) {
      content = attachment;
    } else {
      content = $type_message.val();
    }

    if (content.length === 0) {
      return;
    }
    this.typing = false;
    if (this.timeout) {
      clearTimeout(this.timeout);
    }
    const reply = this.reply_to;

    if (
      this.profile.is_admin === true &&
      frappe.Chat.settings.user.enable_message_tone === 1
    ) {
      frappe.utils.play_sound('chat-message-send');
    }

    const $message = this.make_message(
      content,
      get_time(),
      'recipient',
      this.profile.user,
      null,
      {
        user: frappe.session.user,
        name: frappe.session.user_fullname,
        image: frappe.boot.user && frappe.boot.user.image,
      },
      null,
      {
        quote: reply && {
          message_id: reply.message_id,
          content: reply.content,
          caption: reply.caption,
          outgoing: reply.name === __('You') ? 1 : 0,
          sender: reply.name,
        },
      }
    );
    this.$chat_space_container.append($message);
    $type_message.val('');
    this.cancel_reply();
    scroll_to_bottom(this.$chat_space_container);
    send_message(
      content,
      this.profile.user,
      this.profile.room,
      this.profile.user_email,
      attachment,
      reply && reply.message_id
    ).then((res) => {
      if (res && res.message_id) {
        this.register_reply($message, res.message_id, {
          name: __('You'),
          content: content,
        });
      }
    });
  }

  receive_message(res, time) {
    let chat_type = 'sender';
    // Skip if this is our own outgoing message (sender_user_no would be empty or 'Administrator' for outgoing)
    if (res.sender_user_no === 'Administrator' || res.sender_user_no === this.profile.user) {
      return;
    }

    if (
      this.profile.is_admin === true &&
      $('.chat-element').is(':visible') &&
      frappe.Chat.settings.user.enable_message_tone === 1
    ) {
      frappe.utils.play_sound('chat-message-receive');
    }

    if (this.profile.room_type === 'Guest') {
      if (this.profile.is_admin === true && res.user !== 'Guest') {
        chat_type = 'recipient';
      }
    }

    this.$chat_space_container.append(
      this.make_message(
        res.content,
        time,
        chat_type,
        res.user,
        res.caption,
        null,
        res.file_name,
        { message_id: res.message_id, quote: res.quote, forwarded: res.forwarded }
      )
    );
    scroll_to_bottom(this.$chat_space_container);
  }

  render() {
    this.$wrapper.html(this.$chat_space);
    this.setup_events();

    scroll_to_bottom(this.$chat_space_container);
  }
}
