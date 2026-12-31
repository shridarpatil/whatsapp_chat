import moment from 'moment';

function get_time(time) {
  let current_time;
  if (time) {
    current_time = moment(time);
  } else {
    current_time = moment();
  }
  return current_time.format('h:mm A');
}

function get_date_from_now(dateObj, type) {
  const sameDay = type === 'space' ? '[Today]' : 'h:mm A';
  const elseDay = type === 'space' ? 'MMM D, YYYY' : 'DD/MM/YYYY';
  const result = moment(dateObj).calendar(null, {
    sameDay: sameDay,
    lastDay: '[Yesterday]',
    lastWeek: elseDay,
    sameElse: elseDay,
  });
  return result;
}

function is_date_change(dateObj, prevObj) {
  const curDate = moment(dateObj).format('DD/MM/YYYY');
  const prevDate = moment(prevObj).format('DD/MM/YYYY');
  return curDate !== prevDate;
}

function scroll_to_bottom($element) {
  $element.animate(
    {
      scrollTop: $element[0].scrollHeight,
    },
    300
  );
}

function is_image(filename) {
  const allowedExtensions = /(\.jpg|\.jpeg|\.png|\.gif|\.webp)$/i;
  if (!allowedExtensions.exec(filename)) {
    return false;
  }
  return true;
}

function is_file_url(content) {
  return /^\/(private\/)?files\/[^\n]+$/.test(content || '');
}

// '#' and '?' in a file name would otherwise cut the URL short
function get_file_href(url) {
  return encodeURI(url).replace(/#/g, '%23').replace(/\?/g, '%3F');
}

// Fullscreen viewer for images and PDFs
function show_file_viewer(url, name) {
  const href = get_file_href(url);
  const file_name = name || url.substring(url.lastIndexOf('/') + 1);
  const $viewer = $(`
    <div class='chat-image-viewer'>
      <div class='chat-image-viewer-actions'>
        <a class='chat-image-viewer-download' title='${__('Download')}'>
          ${__('Download')}
        </a>
        <span class='chat-image-viewer-close' title='${__('Close')}'>&times;</span>
      </div>
      ${/\.pdf$/i.test(url) ? '<iframe></iframe>' : '<img>'}
    </div>
  `);
  $viewer.find('img, iframe').attr('src', href);
  $viewer.find('a').attr({ href: href, download: file_name });

  const close = () => {
    $viewer.remove();
    document.removeEventListener('keydown', on_keydown, true);
  };
  const on_keydown = (e) => {
    if (e.key === 'Escape') {
      e.stopPropagation();
      close();
    }
  };
  document.addEventListener('keydown', on_keydown, true);

  $viewer.on('click', (e) => {
    if (!$(e.target).is('img, .chat-image-viewer-download')) close();
  });
  $('body').append($viewer);
}

async function get_rooms(email) {
  const res = await frappe.call({
    type: 'GET',
    method: 'whatsapp_chat.api.contacts.get',
    args: {
      email: email,
    },
  });
  return await res.message;
}

async function get_messages(room, user_no) {
  const res = await frappe.call({
    method: 'whatsapp_chat.api.message.get_all',
    args: {
      room: room,
      user_no: user_no,
    },
  });
  return await res.message;
}

async function send_message(content, user, room, user_no, attachment, reply_to) {
  try {
    const res = await frappe.call({
      method: 'whatsapp_chat.api.message.send',
      args: {
        content: content,
        user: user,
        room: room,
        user_no: user_no,
        attachment: attachment,
        reply_to: reply_to,
      },
    });
    return res.message;
  } catch (error) {
    frappe.msgprint({
      title: __('Error'),
      message: __('Something went wrong. Please refresh and try again.'),
    });
  }
}

async function get_settings(token) {
  const res = await frappe.call({
    type: 'GET',
    method: 'whatsapp_chat.api.config.settings',
    args: {
      token: token,
    },
  });
  return await res.message;
}

async function mark_message_read(room) {
  try {
    await frappe.call({
      method: 'whatsapp_chat.api.message.mark_as_read',
      args: {
        room: room,
      },
    });
  } catch (error) {
    //pass
  }
}


async function create_guest({ email, full_name, message }) {
  const res = await frappe.call({
    method: 'chat.api.user.get_guest_room',
    args: {
      email: email,
      full_name: full_name,
      message: message,
    },
  });
  return await res.message;
}

async function set_typing(room, user, is_typing, is_guest) {
  try {
    await frappe.call({
      method: 'whatsapp_chat.api.message.set_typing',
      args: {
        room: room,
        user: user,
        is_typing: is_typing,
        is_guest: is_guest,
      },
    });
  } catch (error) {
    //pass
  }
}

async function get_session_status(mobile_no) {
  const res = await frappe.call({
    method: 'whatsapp_chat.api.message.get_session_status',
    args: { mobile_no: mobile_no },
  });
  return res.message;
}

async function create_private_room(contact_name, mobile_no, users) {
  const res = await frappe.call({
    method: 'whatsapp_chat.api.contacts.create',
    args: {
      contact_name: contact_name,
      mobile_no: mobile_no,
      users: users
    },
  });
  return res.message;
}

async function set_user_settings(settings) {
  await frappe.call({
    method: 'chat.api.config.user_settings',
    args: {
      settings: settings,
    },
  });
}

function get_avatar_html(room_type, user_email, room_name) {
  let avatar_html;
  if (room_type === 'Direct' && 'desk' in frappe) {
    avatar_html = frappe.avatar(user_email, 'avatar-medium');
  } else {
    avatar_html = frappe.get_avatar('avatar-medium', room_name);
  }
  return avatar_html;
}

function set_notification_count(type) {
  const current_count = frappe.Chat.settings.unread_count;
  if (type === 'increment') {
    $('#chat-notification-count').text(current_count + 1);
    frappe.Chat.settings.unread_count += 1;
  } else {
    if (current_count - 1 === 0) {
      $('#chat-notification-count').text('');
    } else {
      $('#chat-notification-count').text(current_count - 1);
    }
    frappe.Chat.settings.unread_count -= 1;
  }
}

export {
  get_time,
  scroll_to_bottom,
  get_rooms,
  get_messages,
  get_settings,
  create_guest,
  send_message,
  get_date_from_now,
  is_date_change,
  mark_message_read,
  set_typing,
  is_image,
  is_file_url,
  get_file_href,
  show_file_viewer,
  create_private_room,
  get_session_status,
  set_user_settings,
  get_avatar_html,
  set_notification_count,
};
