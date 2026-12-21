/* ALT-CAM: чат-консультант на сайті. Той самий консультант, що відповідає в Telegram-боті.
   Віджет показується лише коли бекенд повідомляє enabled=true (/api/ai/status). */
(function (root) {
  'use strict';
  const doc = root.document;
  if (!doc || root.__altcamAiChat) return;
  root.__altcamAiChat = true;
  const API = (root.ALTCAM_CONTACTS?.apiBase || 'https://alt-cam-crm-api.onrender.com').replace(/\/$/, '');
  const STORE = 'altcam-ai-chat-v1';
  const SAFE_LINK = /^https:\/\/(?:(?:www\.)?alt-cam\.net\.ua|oficeit-pixel\.github\.io|t\.me)\/[^\s<>"']*$/;
  let history = [];
  try {
    const stored = JSON.parse(root.sessionStorage.getItem(STORE) || '[]');
    history = Array.isArray(stored) ? stored.filter(m => m && ['user', 'assistant'].includes(m.role)
      && typeof m.content === 'string').slice(-12).map(m => ({role: m.role, content: m.content.slice(0, 4000)})) : [];
  } catch { history = []; }
  const save = () => { try { root.sessionStorage.setItem(STORE, JSON.stringify(history.slice(-12))); } catch { /* приватний режим */ } };
  const track = (event, data) => root.altcamAnalytics?.(event, data || {});

  function css() {
    const style = doc.createElement('style');
    style.textContent = `.aic-fab{position:fixed;z-index:85;left:22px;bottom:22px;display:flex;align-items:center;gap:8px;padding:12px 16px;border:0;border-radius:999px;background:#ffcc00;color:#121212;font:800 14px/1 Inter,Arial,sans-serif;box-shadow:0 12px 30px rgba(0,0,0,.28);cursor:pointer}
.aic-panel{position:fixed;z-index:1100;left:22px;bottom:84px;display:flex;flex-direction:column;width:min(380px,calc(100vw - 24px));height:min(560px,calc(100vh - 120px));border-radius:16px;background:#fff;color:#161619;box-shadow:0 25px 70px rgba(0,0,0,.35);font:14px/1.45 Inter,Arial,sans-serif;overflow:hidden}
.aic-fab[hidden],.aic-offer[hidden],.aic-panel[hidden]{display:none}
.aic-offer{position:fixed;left:12px;bottom:124px;z-index:86;box-sizing:border-box;width:min(320px,calc(100vw - 24px));padding:18px;border:1px solid #ffcc00;border-radius:16px;background:#161619;color:#fff;font:15px/1.5 Inter,Arial,sans-serif;box-shadow:0 12px 30px #0005}
.aic-offer p{margin:0 0 12px}.aic-offer a,.aic-offer button{display:inline-block;padding:10px 14px;border-radius:8px;border:1px solid #ffcc00;font:inherit;cursor:pointer}.aic-offer a{background:#ffcc00;color:#121212;text-decoration:none}.aic-offer button{margin-left:8px;background:transparent;color:#fff}
.aic-head{display:flex;align-items:center;justify-content:space-between;padding:12px 14px;background:#161619;color:#fff}.aic-head b{color:#ffcc00}.aic-head button{border:0;background:none;color:#fff;font-size:24px;cursor:pointer}
.aic-log{flex:1;overflow:auto;padding:12px;background:#f5f5f7}.aic-msg{max-width:88%;margin:0 0 8px;padding:9px 11px;border-radius:12px;white-space:pre-wrap;overflow-wrap:anywhere}.aic-msg a{color:#6e5900;font-weight:700}
.aic-user{margin-left:auto;background:#ffcc00}.aic-bot{background:#fff;border:1px solid #e2e2e6}.aic-form{display:flex;gap:6px;padding:10px;border-top:1px solid #e2e2e6}.aic-form textarea{flex:1;min-height:42px;max-height:110px;padding:9px;border:1px solid #d5d5da;border-radius:10px;font:inherit;resize:none}
.aic-form button,.aic-lead button{border:0;border-radius:10px;padding:0 14px;background:#161619;color:#ffcc00;font-weight:900;cursor:pointer}.aic-lead{display:grid;gap:6px;margin:6px 0 10px;padding:10px;border:1px dashed #c9b34d;border-radius:12px;background:#fffbe6}.aic-lead input{min-height:40px;padding:8px;border:1px solid #d5d5da;border-radius:8px;font:inherit}.aic-lead button{min-height:40px}
.aic-note{padding:0 12px 8px;color:#73737b;font-size:11px;background:#fff}
@media(max-width:760px){.aic-fab{left:12px;bottom:68px;padding:11px 14px}.aic-panel{left:12px;bottom:124px;height:min(520px,calc(100vh - 150px))}}`;
    doc.head.append(style);
  }

  function linkify(node, text) {
    const parts = String(text).split(/(https:\/\/[^\s<>"']+)/g);
    for (const part of parts) {
      const clean = part.replace(/[).,;!?]+$/, '');
      if (SAFE_LINK.test(clean)) {
        const a = doc.createElement('a');
        a.href = clean; a.textContent = clean.includes('?cart=') ? 'Відкрити кошик із підбором' : clean;
        a.target = '_blank'; a.rel = 'noopener noreferrer';
        node.append(a, part.slice(clean.length));
      } else node.append(part);
    }
  }

  function build({managerChat = false, aiEnabled = true, whatsappPreference = false} = {}) {
    css();
    const fab = doc.createElement('button');
    fab.type = 'button'; fab.className = 'aic-fab'; fab.setAttribute('aria-expanded', 'false');
    fab.textContent = '💬 Підібрати обладнання';
    const panel = doc.createElement('section');
    panel.className = 'aic-panel'; panel.hidden = true; panel.setAttribute('aria-label', 'Консультант ALT-CAM');
    panel.innerHTML = '<div class="aic-head"><span><b>ALT-CAM</b> · консультант</span><button type="button" aria-label="Закрити">×</button></div>' +
      '<div class="aic-log" role="log" aria-live="polite"></div>' +
      '<p class="aic-note">Автоматичний помічник ALT-CAM. Ціни — з каталогу; наявність і суму підтверджує менеджер. Історію передамо менеджеру після надсилання форми.</p>' +
      '<button type="button" class="aic-manager">Покликати менеджера</button>' +
      '<form class="aic-form"><textarea name="q" maxlength="1500" required placeholder="Напишіть, що потрібно захистити…" aria-label="Ваше запитання"></textarea><button>➤</button></form>';
    doc.body.append(fab, panel);
    const log = panel.querySelector('.aic-log'), form = panel.querySelector('.aic-form'), input = form.elements.namedItem('q');

    function bubble(role, text) {
      const p = doc.createElement('p');
      p.className = 'aic-msg ' + (role === 'user' ? 'aic-user' : 'aic-bot');
      if (role === 'user' || role === 'manager') p.textContent = text; else linkify(p, text);
      log.append(p); log.scrollTop = log.scrollHeight; return p;
    }
    const managerButton = panel.querySelector('.aic-manager');
    const threadKey = 'altcam-private-web-thread';
    let thread = {};
    try { thread = JSON.parse(root.sessionStorage.getItem(threadKey) || '{}') || {}; } catch {}
    if (!/^[A-Za-z0-9_-]{43}$/.test(thread.token || '')) thread = {};
    const saveThread = () => { try { root.sessionStorage.setItem(threadKey, JSON.stringify(thread)); } catch {} };
    let humanMode = managerChat && !aiEnabled, cursor = '0', starter, busyPoll = false, contacts, deliveryForm;
    if (managerChat) panel.querySelector('.aic-note').textContent =
      'Натисніть «Покликати менеджера», щоб отримувати відповіді в чаті сайту. Telegram і WhatsApp не підключаються автоматично.';
    if (!aiEnabled) fab.textContent = '💬 Чат із менеджером';

    async function request(path, data, privateRoute = true) {
      const headers = {'Accept': 'application/json'};
      if (privateRoute) headers.Authorization = 'Bearer ' + thread.token;
      if (data !== undefined) headers['Content-Type'] = 'application/json';
      const ctrl = new AbortController();
      const deadline = root.setTimeout(() => ctrl.abort(), 14000);
      try {
        const res = await root.fetch(API + '/api/web-chat/' + path, {method: data === undefined ? 'GET' : 'POST',
          headers, cache: 'no-store', signal: ctrl.signal, body: data === undefined ? undefined : JSON.stringify(data)});
        const value = await res.json().catch(() => ({}));
        if (!res.ok || !value.ok) throw Object.assign(new Error(value.error || 'network'), {status: res.status});
        return value;
      } finally { root.clearTimeout(deadline); }
    }

    async function ensureThread() {
      if (thread.token) return;
      if (!starter) starter = request('start', {}, false).then(value => {
        if (!/^[A-Za-z0-9_-]{43}$/.test(value.token || '')) throw new Error('thread');
        thread = {token: value.token}; saveThread();
      }).finally(() => { starter = null; });
      await starter;
    }

    function option(text, action) {
      const el = doc.createElement('button'); el.textContent = text; el.type = 'button'; el.addEventListener('click', action); return el;
    }
    function line(text) {
      const el = doc.createElement('p'); el.textContent = text; return el;
    }
    function safeAnchor(text, url) {
      const a = doc.createElement('a'); a.textContent = text; a.href = url; a.target = '_blank'; a.rel = 'noopener noreferrer'; return a;
    }
    function validCompanyUrl(raw) {
      try {
        const u = new URL(raw);
        return u.origin === 'https://wa.me' && /^\/[1-9][0-9]{7,14}$/.test(u.pathname)
          && !u.hash && [...u.searchParams.keys()].join(',') === 'text'
          && /^[A-Za-z0-9_-]{16}$/.test(u.searchParams.get('text') || '');
      } catch { return false; }
    }
    function contactPanel(v) {
      const key = JSON.stringify([v.telegram_linked,v.whatsapp_opted_in,v.whatsapp_url]);
      if (contacts?.dataset.mode === key) return;
      contacts?.remove();
      contacts = doc.createElement('div');
      contacts.className = 'aic-lead';
      contacts.dataset.mode = key;
      if (v.telegram_linked) contacts.append(line('Telegram підключено до цього запиту.'));
      else contacts.append(option('Погоджуюсь підключити Telegram', async e => {
        e.currentTarget.disabled = true;
        const control = e.currentTarget;
        try {
          const x = await request('telegram', {consent:true});
          if (!/^https:\/\/t\.me\/[A-Za-z0-9_]{5,32}\?start=w[A-Za-z0-9_-]{43}$/.test(x.url)) throw new Error('unsafe link');
          contacts.querySelector('.aic-tg-start')?.remove();
          const link = safeAnchor('Відкрити Telegram і натиснути Start', x.url);
          link.className = 'aic-tg-start'; contacts.append(link);
        } catch { bubble('assistant', 'Telegram не підключено. Продовжуйте у вебчаті.'); }
        finally { control.disabled = false; }
      }));
      if (whatsappPreference) {
        if (v.whatsapp_opted_in) {
          contacts.append(line('WhatsApp дозволено для ручної відповіді менеджера.'), option('Скасувати дозвіл WhatsApp', async () => {
            try { await request('whatsapp',{consent:false}); await poll(); }
            catch { bubble('assistant', 'Не вдалося підтвердити скасування дозволу.'); }
          }));
        } else {
          const prefs = doc.createElement('form');
          prefs.setAttribute('aria-label','Перевага WhatsApp');
          const label = doc.createElement('label');
          const consent = doc.createElement('input');
          consent.type='checkbox'; consent.required=true;
          label.append(consent,' Погоджуюсь, щоб менеджер вручну написав мені у WhatsApp');
          const number = doc.createElement('input');
          number.type='tel'; number.required=true; number.maxLength=32; number.autocomplete='tel';
          number.placeholder='Міжнародний номер +…'; number.setAttribute('aria-label','Номер WhatsApp');
          const submit = doc.createElement('button'); submit.textContent='Зберегти дозвіл WhatsApp';
          prefs.append(label,number,submit);
          prefs.addEventListener('submit',async ev=>{
            ev.preventDefault(); submit.disabled=true;
            try { await request('whatsapp',{consent:consent.checked,phone:number.value.trim()}); await poll(); }
            catch { bubble('assistant','Дозвіл не збережено. Перевірте міжнародний номер і позначку згоди.'); }
            finally { submit.disabled=false; }
          });
          contacts.append(prefs);
        }
      }
      if (validCompanyUrl(v.whatsapp_url)) contacts.append(safeAnchor('Відкрити WhatsApp ALT-CAM',v.whatsapp_url));
      log.append(contacts);
    }

    function renderDelivery(question) {
      const field = question?.field;
      if (!['name','phone','city','branch','locker','address'].includes(field) || typeof question.label !== 'string') {
        deliveryForm?.remove(); deliveryForm = null; return;
      }
      if (deliveryForm?.dataset.field === field) return;
      deliveryForm?.remove();
      const ask = doc.createElement('form'); ask.className = 'aic-lead'; ask.dataset.field = field;
      ask.setAttribute('aria-label', 'Уточнення доставки');
      const label = doc.createElement('label'); label.textContent = question.label;
      const value = doc.createElement('input'); value.required = true; value.maxLength = 200;
      if (field === 'phone') value.type = 'tel';
      if (field === 'branch' || field === 'locker') value.inputMode = 'numeric';
      label.append(value);
      const save = doc.createElement('button'); save.type = 'submit'; save.textContent = 'Зберегти для доставки';
      const feedback = line(''); feedback.setAttribute('role','status');
      ask.append(label, save, feedback);
      ask.addEventListener('submit', async e => {
        e.preventDefault();
        if (save.disabled) return;
        save.disabled=true;
        try { await request('delivery', {field, answer:value.value}); value.value=''; await poll(); }
        catch (e) {
          if (e.status === 409) await poll();
          else feedback.textContent = e.status === 422 ? question.label : 'Не вдалося підтвердити збереження. Спробуйте ще раз.';
        } finally { save.disabled=false; }
      });
      deliveryForm=ask; log.append(ask); log.scrollTop=log.scrollHeight;
    }

    async function poll() {
      if (!thread.token || panel.hidden || busyPoll) return;
      busyPoll = true;
      try {
        const v = await request('inbox?after=' + cursor);
        thread.handed = v.handed_off === true; thread.closed = v.closed === true; saveThread();
        for (const m of v.messages || []) {
          if (!/^\d+$/.test(m.id || '') || typeof m.text !== 'string') continue;
          if (m.role === 'manager') bubble('manager','Менеджер: '+m.text);
          if (m.role === 'user') bubble('user',m.text);
          if (m.role === 'system') bubble('manager',m.text);
          cursor = m.id;
        }
        if (thread.handed) { managerButton.hidden = true; if (!thread.closed) contactPanel(v); }
        renderDelivery(v.delivery_question);
        if (thread.closed) { contacts?.remove(); contacts = null; input.placeholder = 'Запит закрито'; }
      } catch (e) {
        if (e.status === 401) {
          thread={}; saveThread(); cursor='0'; renderDelivery(null); contacts?.remove(); contacts=null; managerButton.hidden=false;
          bubble('assistant','Доступ до попереднього чату минув. Можна створити новий запит.');
        }
      } finally { busyPoll = false; }
    }

    async function inviteManager() {
      humanMode = true;
      try {
        await ensureThread();
        const prior = [...history].reverse().find(entry => entry.role === 'user');
        if (!input.value && prior) input.value = prior.content.slice(0,1500);
        bubble('assistant','Ваше наступне повідомлення отримає менеджер. Відповідь з’явиться тут.');
        input.focus();
      } catch { leadForm(''); }
    }
    async function sendWeb(text) {
      await ensureThread();
      if (thread.closed) { bubble('assistant','Цей запит закрито. Для нового запиту відкрийте новий чат.'); return; }
      if (thread.pending?.text !== text) thread.pending = {text,id:root.crypto.randomUUID()};
      saveThread();
      await request('messages',{message:text,request_id:thread.pending.id});
      thread.handed = true; delete thread.pending; saveThread(); await poll();
    }
    if (managerChat) root.setInterval(() => { if (thread.handed && !thread.closed) poll(); }, 6000);

    function leadForm(telegramLink) {
      const existing = log.querySelector('.aic-lead');
      if (existing) { existing.scrollIntoView({block: 'nearest'}); return; }
      const box = doc.createElement('form');
      box.className = 'aic-lead';
      box.innerHTML = '<b>Передати питання менеджеру</b><input name="name" placeholder="Ваше ім’я" autocomplete="name">' +
        '<input name="phone" type="tel" required placeholder="Телефон +380…" autocomplete="tel"><button>Надіслати</button>';
      if (telegramLink && /^https:\/\/t\.me\/[A-Za-z0-9_]{5,32}\?start=[A-Za-z0-9_-]{1,64}$/.test(telegramLink)) {
        const a = doc.createElement('a'); a.href = telegramLink; a.target = '_blank'; a.rel = 'noopener noreferrer';
        a.textContent = 'або продовжити в Telegram'; box.append(a);
      }
      box.addEventListener('submit', async event => {
        event.preventDefault();
        const transcript = history.map(m => (m.role === 'user' ? 'Клієнт: ' : 'Консультант: ') + m.content).join('\n').slice(-3500);
        const lead = root.AltcamLead;
        if (!lead) { bubble('assistant', 'Форма тимчасово недоступна. Напишіть нам у Telegram @AltCamSecurityUaBot.'); return; }
        const payload = lead.buildLeadPayload('ai_chat', {name: box.elements.namedItem('name').value, phone: box.elements.namedItem('phone').value,
          message: 'Запит із чату на сайті\n' + transcript});
        const result = await lead.submit(box, box.querySelector('button'), payload.message, () => lead.post('/site-lead', payload));
        if (result) track('ai_chat_lead',{lead_receipt:lead.leadReceipt?.(result)});
      });
      log.append(box); log.scrollTop = log.scrollHeight;
    }
    let returnFocus = null;
    function open(state) {
      panel.hidden = !state; fab.setAttribute('aria-expanded', String(state));
      if (state) {
        if (!log.childElementCount) {
          if (history.length) history.forEach(m => bubble(m.role, m.content));
          else bubble('assistant', 'Вітаю! Підкажу з вибором камер, реєстратора, домофона чи Ajax. Скільки камер потрібно і де — вулиця чи приміщення?');
        }
        if (managerChat) ensureThread().then(poll).catch(() => {});
        setTimeout(() => input.focus(), 50); track('ai_chat_open');
      } else if (returnFocus) {
        const restore = returnFocus; returnFocus = null; restore();
      }
    }
    fab.addEventListener('click', () => open(panel.hidden));
    managerButton.addEventListener('click', () => managerChat ? inviteManager() : leadForm(''));
    panel.querySelector('.aic-head button').addEventListener('click', () => open(false));
    input.addEventListener('keydown', event => { if (event.key === 'Enter' && !event.shiftKey) { event.preventDefault(); form.requestSubmit(); } });
    form.addEventListener('submit', async event => {
      event.preventDefault();
      const text = input.value.trim();
      if (!text || form.dataset.busy) return;
      form.dataset.busy = '1'; input.value = '';
      if (managerChat && (humanMode || thread.handed)) {
        try { await sendWeb(text); }
        catch { input.value = text; bubble('assistant','Не вдалося підтвердити збереження. Можна повторити той самий текст.'); }
        finally { delete form.dataset.busy; }
        return;
      }
      history.push({role: 'user', content: text}); save(); bubble('user', text);
      const wait = bubble('assistant', '…');
      const controller = new AbortController();
      const timer = setTimeout(() => controller.abort(), 65000);
      try {
        const response = await root.fetch(API + '/api/ai/chat', {method: 'POST', headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({messages: history.slice(-12)}), signal: controller.signal});
        const data = await response.json().catch(() => ({}));
        if (response.status === 429) throw new Error('rate');
        if (!response.ok || !data.ok || !data.reply) throw new Error('fail');
        wait.remove(); bubble('assistant', data.reply);
        if (data.cart_url && SAFE_LINK.test(data.cart_url) && !data.reply.includes(data.cart_url)) bubble('assistant', data.cart_url);
        history.push({role: 'assistant', content: data.reply}); save();
        if (data.handoff && managerChat) bubble('assistant','Натисніть «Покликати менеджера», щоб продовжити тут.');
        else if (data.handoff) leadForm(data.telegram_link);
        track('ai_chat_reply', {handoff: data.handoff || ''});
      } catch (error) {
        wait.remove();
        bubble('assistant', error.message === 'rate' ? 'Забагато запитань поспіль — зачекайте хвилину, будь ласка.'
          : 'Не вдалося отримати відповідь. Залиште телефон — менеджер зв’яжеться з вами.');
        if (error.message !== 'rate' && !managerChat) leadForm('');
      } finally { clearTimeout(timer); delete form.dataset.busy; }
    });
    return managerChat ? { openManager(restore) {
      returnFocus = restore;
      try {
        const local = JSON.parse(root.sessionStorage.getItem(threadKey) || '{}') || {};
        if (/^[A-Za-z0-9_-]{43}$/.test(local.token || '') && local.token !== thread.token && local.orderLinked) {
          thread=local; cursor='0'; log.replaceChildren(); contacts=null; deliveryForm=null;
        } else if (local.token === thread.token && local.orderLinked) {
          thread.orderLinked=true; thread.handed=true;
        }
      } catch {}
      open(true);
      if (!thread.handed && !humanMode) void inviteManager();
    } } : null;
  }

  async function init() {
    let status;
    const controller = new AbortController();
    // The free backend can take 50+ seconds to wake; do not cache a network failure.
    const timeout = setTimeout(() => controller.abort(), 65000);
    try {
      const response = await root.fetch(API + '/api/ai/status', {cache:'no-store',signal:controller.signal});
      if (!response.ok) throw new Error('status unavailable');
      status = await response.json();
    } finally { clearTimeout(timeout); }
    if (status?.manager_chat === true) {
      return build({managerChat:true,aiEnabled:status.enabled === true,whatsappPreference:status.whatsapp_preference === true});
    }
    if (root.ALTCAM_CONTACTS?.consultantUrl) {
      css();
      const link = doc.createElement('a');
      link.className = 'aic-fab'; link.href = root.ALTCAM_CONTACTS.consultantUrl;
      link.textContent = '💬 Консультація в Telegram'; link.target = '_blank'; link.rel = 'noopener noreferrer';
      link.addEventListener('click', () => track('click_telegram', {location: 'consultant_widget'}));
      link.hidden = true;
      const offer = doc.createElement('aside');
      offer.className = 'aic-offer'; offer.hidden = true;
      offer.setAttribute('aria-label', 'Консультація ALT-CAM');
      const text = doc.createElement('p');
      text.textContent = 'Потрібна допомога з обладнанням чи монтажем? Напишіть нашому консультанту.';
      const write = doc.createElement('a');
      write.href = link.href; write.target = link.target; write.rel = link.rel;
      write.textContent = 'Написати';
      const later = doc.createElement('button');
      later.type = 'button'; later.textContent = 'Пізніше';
      const key = 'altcam-consultation-offer-seen';
      function dismiss() {
        offer.hidden = true; link.hidden = false;
        try { root.sessionStorage.setItem(key, '1'); } catch {}
      }
      write.addEventListener('click', () => {
        dismiss(); track('click_telegram', {location: 'consultation_offer'});
      });
      later.addEventListener('click', dismiss);
      offer.addEventListener('keydown', event => { if (event.key === 'Escape') dismiss(); });
      offer.append(text, write, later);
      doc.body.append(link, offer);
      let seen = false;
      try { seen = root.sessionStorage.getItem(key) === '1'; } catch {}
      if (seen) link.hidden = false;
      else {
        let scheduled = false;
        root.addEventListener('scroll', () => {
          if (scheduled || root.scrollY < 40) return;
          scheduled = true;
          root.setTimeout(() => { offer.hidden = false; }, 12000);
        }, {passive: true});
      }
      return;
    }
    if (status?.enabled === true) build();
  }
  const domReady = doc.readyState === 'loading'
    ? new Promise(resolve => doc.addEventListener('DOMContentLoaded', resolve, {once:true}))
    : Promise.resolve();
  let ready;
  root.AltcamGetWebChat = () => domReady.then(() => {
    if (!ready) ready = init().catch(() => { ready = null; return null; });
    return ready;
  });
  root.AltcamWebChatReady = root.AltcamGetWebChat();
})(typeof window !== 'undefined' ? window : globalThis);
