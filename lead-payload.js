(function (root) {
  'use strict';
  function normalizePhone(value) {
    let phone = String(value || '').trim().replace(/[\s()\-]/g, '');
    if (/^0\d{9}$/.test(phone)) phone = '+38' + phone;
    else if (/^380\d{9}$/.test(phone)) phone = '+' + phone;
    return phone;
  }
  function buildLeadPayload(type, {name, phone, email, details = {}, message} = {}, location = root.location) {
    const client = {name: String(name || '').trim(), phone: normalizePhone(phone), email: String(email || '').trim()};
    return {
      type, client, details,
      message: String(message || '').trim() || `Ім’я: ${client.name}\nТелефон: ${client.phone}`,
      page: location.pathname,
      source: location.origin + location.pathname,
    };
  }
  let warmed = false;
  function warmup() {
    if (warmed) return;
    warmed = true;
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 65000);
    const base = (root.ALTCAM_CONTACTS?.apiBase || 'https://alt-cam-crm-api.onrender.com').replace(/\/$/, '');
    root.fetch(base + '/health', {mode:'cors', cache:'no-store', signal:controller.signal})
      .then(response => { if (!response.ok) warmed = false; })
      .catch(() => { warmed = false; }).finally(() => clearTimeout(timer));
  }
  if (root.document) {
    for (const event of ['focusin', 'input']) root.document.addEventListener(event, e => {
      if (e.target.closest?.('form')) warmup();
    });
  }
  // Coalesce duplicate submissions from different UI handlers. Keep only active
  // requests; failures must remain retryable and completed orders are not cached.
  const pendingPosts = new Map();
  const WEB_THREAD_KEY = 'altcam-private-web-thread';
  const validWebToken = token => /^[A-Za-z0-9_-]{43}$/.test(token || '');
  let checkoutThreadPending;
  async function checkoutThread() {
    try {
      const cached = JSON.parse(root.sessionStorage.getItem(WEB_THREAD_KEY) || '{}') || {};
      if (validWebToken(cached.token) && !cached.closed && !cached.orderLinked) return cached.token;
      if (!checkoutThreadPending) {
        const ctrl = new AbortController();
        const deadline = setTimeout(() => ctrl.abort(), 4000);
        const base = (root.ALTCAM_CONTACTS?.apiBase || 'https://alt-cam-crm-api.onrender.com').replace(/\/$/, '');
        checkoutThreadPending = root.fetch(base + '/api/web-chat/start', {
          method:'POST', headers:{'Content-Type':'application/json'}, body:'{}',
          cache:'no-store', signal:ctrl.signal
        }).then(async response => {
          const body = await response.json();
          if (!response.ok || !validWebToken(body.token)) return '';
          root.sessionStorage.setItem(WEB_THREAD_KEY, JSON.stringify({token:body.token}));
          return body.token;
        }).finally(() => { clearTimeout(deadline); checkoutThreadPending=null; });
      }
      return await checkoutThreadPending;
    } catch { return ''; }
  }
  function rememberCheckoutThread(token) {
    try {
      const local = JSON.parse(root.sessionStorage.getItem(WEB_THREAD_KEY) || '{}') || {};
      if (validWebToken(token) && local.token === token) {
        root.sessionStorage.setItem(WEB_THREAD_KEY, JSON.stringify({...local, handed:true, orderLinked:true}));
      }
    } catch {}
  }
  function post(path, payload, webToken = '') {
    if (path !== '/api/orders' || !validWebToken(webToken)) webToken = '';
    if (path === '/site-lead' || path === '/api/orders') {
      payload = apiPayload(payload, path === '/api/orders');
      path = '/api/lead';
    }
    const body = JSON.stringify(payload);
    const key = path + '\n' + body + '\n' + webToken;
    if (pendingPosts.has(key)) return pendingPosts.get(key);
    // Defer transport until the map entry exists, including synchronous errors.
    const request = Promise.resolve().then(() => sendPost(path, payload, body, webToken));
    const tracked = request.finally(() => pendingPosts.delete(key));
    pendingPosts.set(key, tracked);
    return tracked;
  }
  // Turnstile is loaded only when the API explicitly demands a challenge.
  // The public site key is safe to expose; the verification secret stays on Render.
  let turnstileScript, challengeQueue = Promise.resolve();
  function loadTurnstile() {
    if (root.turnstile?.render) return Promise.resolve(root.turnstile);
    if (!root.document?.head) return Promise.reject(new Error('challenge_unavailable'));
    if (!turnstileScript) {
      turnstileScript = new Promise((resolve, reject) => {
        const script = root.document.createElement('script');
        const finish = (error) => {
          clearTimeout(timer);
          if (error) { script.remove(); reject(error); }
          else resolve(root.turnstile);
        };
        const timer = setTimeout(() => finish(new Error('challenge_timeout')), 15000);
        script.src = 'https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit';
        script.async = true;
        script.onload = () => root.turnstile?.render ? finish() : finish(new Error('challenge_unavailable'));
        script.onerror = () => finish(new Error('challenge_unavailable'));
        root.document.head.append(script);
      }).catch(error => { turnstileScript = null; throw error; });
    }
    return turnstileScript;
  }
  async function solveChallenge(sitekey) {
    if (typeof sitekey !== 'string' || !/^[A-Za-z0-9_-]{1,128}$/.test(sitekey)) throw new Error('challenge_unavailable');
    const doc = root.document, api = await loadTurnstile();
    return new Promise((resolve, reject) => {
      const dialog = doc.createElement('dialog'), label = doc.createElement('h2');
      const host = doc.createElement('div'), cancel = doc.createElement('button');
      label.textContent = 'Підтвердьте, що ви людина';
      cancel.type = 'button'; cancel.textContent = 'Скасувати';
      dialog.setAttribute('aria-label', label.textContent);
      dialog.append(label, host, cancel); doc.body.append(dialog);
      let id, done = false;
      const finish = (error, token) => {
        if (done) return;
        done = true; clearTimeout(timer);
        if (id !== undefined) api.remove(id);
        dialog.remove();
        if (error) reject(error); else resolve(token);
      };
      const fail = () => finish(new Error('challenge_not_completed'));
      const timer = setTimeout(fail, 120000);
      cancel.addEventListener('click', fail);
      dialog.addEventListener('cancel', fail);
      try {
        dialog.showModal();
        id = api.render(host, {sitekey, action:'altcam_lead', language:'uk',
          callback: token => finish(null, token), 'error-callback':fail, 'expired-callback':fail});
      } catch { fail(); }
    });
  }
  function queuedChallenge(sitekey) {
    const promise = challengeQueue.then(() => solveChallenge(sitekey));
    challengeQueue = promise.catch(() => {});
    return promise;
  }
  async function sendJson(path, body, webToken, challenge = '') {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), path === '/api/lead' ? 65000 : 12000);
    try {
      const base = (root.ALTCAM_CONTACTS?.apiBase || 'https://alt-cam-crm-api.onrender.com').replace(/\/$/, '');
      const response = await root.fetch(base + path, {
        method:'POST', headers:{'Content-Type':'application/json',
          ...(webToken ? {Authorization:'Bearer ' + webToken} : {}),
          ...(challenge ? {'X-Altcam-Turnstile':challenge} : {})},
        body, signal:controller.signal
      });
      return {response, result:await response.json()};
    } finally { clearTimeout(timer); }
  }
  async function sendPost(path, payload, body, webToken) {
    let identity;
    if (path === '/api/lead' && root.crypto?.subtle && typeof TextEncoder !== 'undefined') {
      const digest = await root.crypto.subtle.digest('SHA-256', new TextEncoder().encode(body));
      const hash = Array.from(new Uint8Array(digest), n => n.toString(16).padStart(2, '0')).join('');
      const storageKey = 'altcam-pending-' + hash;
      let saved;
      try { saved = JSON.parse(root.sessionStorage?.getItem(storageKey) || 'null'); } catch {}
      const key = saved?.hash === hash && /^[a-f0-9]{32}$/.test(saved.key)
        ? saved.key : Array.from(root.crypto.getRandomValues(new Uint8Array(16)), n => n.toString(16).padStart(2, '0')).join('');
      identity = {storageKey, key};
      // Persist only a fingerprint and random identifier, never contact details.
      try { root.sessionStorage?.setItem(storageKey, JSON.stringify({hash, key})); } catch {}
      payload = {...payload, request_id:key};
      body = JSON.stringify(payload);
    }
    // CRM persists first and retries failed Telegram delivery. Do not send a
    // parallel unauthenticated browser beacon to a Google Apps Script endpoint.
    let {response, result} = await sendJson(path, body, webToken);
    if (path === '/api/lead' && response.status === 403 && result?.error === 'challenge_required') {
      const token = await queuedChallenge(result.sitekey);
      ({response, result} = await sendJson(path, body, webToken, token));
    }
    if (!response.ok || result?.ok !== true) throw new Error('lead_not_accepted');
      if (identity) {
        try {
          const saved = JSON.parse(root.sessionStorage?.getItem(identity.storageKey) || 'null');
          if (saved?.key === identity.key) root.sessionStorage.removeItem(identity.storageKey);
        } catch {}
      }
    return result;
  }
  function attribution() {
    const key='altcam-first-touch';
    try {
      const stored=root.sessionStorage?.getItem(key);
      if(stored) return JSON.parse(stored);
    } catch {}
    const params=typeof URLSearchParams==='undefined'?{get:()=>null}:new URLSearchParams(root.location?.search || '');
    const data={};
    for(const key of ['utm_source','utm_medium','utm_campaign','utm_term','utm_content'])data[key]=(params.get(key)||'').slice(0,200);
    try { const ref=new URL(root.document?.referrer||''); data.referrer=ref.origin+ref.pathname; } catch {data.referrer='';}
    try {root.sessionStorage?.setItem(key,JSON.stringify(data));} catch {}
    return data;
  }
  function apiPayload(payload, cart=false) {
    const client=payload.client||payload.customer||payload;
    const details=payload.details||{};
    const source_form=cart?'cart':({contact_form:'hero',quote_confirmation:'calculator',catalog_consultation:'consultation',ai_chat:'consultation',quiz:'quiz',chat_widget:'chat_widget'})[payload.type]||'consultation';
    const formId={hero:'lead-form',calculator:'quote-confirm-form',quiz:'security-quiz',cart:'checkout-form',consultation:'consult-form',chat_widget:'contact-widget-form'}[source_form];
    const website=root.document?.getElementById?.(formId)?.querySelector?.('[name="website"]')?.value||'';
    return {name:client.name||'',phone:normalizePhone(client.phone),email:client.email||'',source_form,
      object:{...details,...(payload.diagnostics||{}),type:details.object||payload.object||''},
      calculation:payload.quote||details.quote||{},cart:payload.items||[],comment:payload.message||payload.comment||'',
      ...attribution(),page_url:payload.source||((root.location?.origin||'')+(root.location?.pathname||'')),
      website,delivery:payload.delivery,needs_installation:payload.needs_installation,installation:payload.installation,consultation:payload.consultation};
  }
  function leadReceipt(result) {
    if (result?.ok !== true) return '';
    if (typeof result.order_number === 'string' && /^WEB-\d{8}-[A-F0-9]{6}$/.test(result.order_number)) {
      return 'order:' + result.order_number;
    }
    const value = result.id ?? result.lead_id;
    return /^(?:[1-9]\d{0,17})$/.test(String(value ?? '')) ? 'lead:' + value : '';
  }
  function telegramContinueLink(result) {
    const url = result && typeof result.telegram_link === 'string' ? result.telegram_link : '';
    // Accept only our client bot; preserve the signed order/lead start payload.
    return /^https:\/\/t\.me\/AltCamSecurityUaBot\?start=[A-Za-z0-9_-]{1,64}$/i.test(url) ? url : '';
  }
  function showResult(form, success, message, result) {
    const doc = form.ownerDocument;
    let status = form.querySelector('[data-lead-result]');
    if (!status) {
      status = doc.createElement('div');
      status.dataset.leadResult = '';
      status.className = 'lead-result';
      status.tabIndex = -1;
      form.append(status);
    }
    status.replaceChildren();
    status.setAttribute('role', success ? 'status' : 'alert');
    const contacts = root.ALTCAM_CONTACTS || {};
    const text = doc.createElement('p');
    text.textContent = success
      ? `Дякуємо! Заявку отримано. Ми зв’яжемося з вами ${contacts.responseTime || 'найближчим часом'}.`
      : 'Не вдалося підтвердити отримання заявки. Вона могла зберегтися. Уточніть у менеджера, перш ніж надсилати повторно:';
    status.append(text);
    const continueUrl = success ? telegramContinueLink(result) || contacts.consultantUrl : '';
    if (continueUrl) {
      const link = doc.createElement('a');
      link.textContent = 'Продовжити з ШІ-консультантом у Telegram';
      link.href = continueUrl; link.target = '_blank'; link.rel = 'noopener noreferrer';
      link.className = 'lead-telegram-continue';
      status.append(link);
      root.altcamAnalytics?.('lead_telegram_link_shown');
    }
    if (!success) {
      root.altcamAnalytics?.('lead_fallback_shown');
      const instructions = doc.createElement('p');
      instructions.textContent = 'Скопіюйте заявку нижче, відкрийте зручний месенджер і вставте її в чат. Автоматично текст не передається.';
      status.append(instructions);
      const draft = doc.createElement('textarea');
      draft.value = message; draft.readOnly = true;
      draft.setAttribute('aria-label', 'Збережений текст заявки');
      draft.style.cssText = 'display:block;width:100%;min-height:100px;box-sizing:border-box';
      status.append(draft);
      const links = [];
      if (contacts.consultantUrl) links.push(['Telegram', contacts.consultantUrl]);
      else if (contacts.telegram) links.push(['Telegram', `https://t.me/${encodeURIComponent(contacts.telegram.replace(/^@/, ''))}?text=${encodeURIComponent(message)}`]);
      if (contacts.whatsapp) links.push(['WhatsApp', `https://wa.me/${contacts.whatsapp.replace(/\D/g, '')}`]);
      if (contacts.viber) links.push(['Viber', `viber://chat?number=${encodeURIComponent(contacts.viber)}`]);
      if (contacts.phone) links.push(['Зателефонувати', `tel:${normalizePhone(contacts.phone)}`]);
      for (const [label, url] of links) {
        const link = doc.createElement('a');
        link.textContent = label; link.href = url;
        link.target = '_blank'; link.rel = 'noopener noreferrer';
        link.style.marginRight = '1rem'; status.append(link);
      }
      const copy = doc.createElement('button');
      copy.type = 'button'; copy.textContent = 'Скопіювати текст заявки';
      copy.addEventListener('click', async () => {
        try { await root.navigator.clipboard.writeText(message); copy.textContent = 'Скопійовано'; }
        catch {
          draft.focus(); draft.select();
        }
      });
      status.append(copy);
    }
    status.focus();
  }
  async function submit(form, button, message, send) {
    if (form.dataset.leadBusy === 'true') return false;
    const phone = form.querySelector('[name="phone"], [name="quotePhone"], [name="quizContact"]');
    if (phone) {
      let error = form.querySelector('[data-phone-error]');
      if (!error) {
        error = form.ownerDocument.createElement('p'); error.dataset.phoneError = '';
        error.id = `${form.id}-phone-error`; error.setAttribute('role','alert');
        phone.after(error); phone.setAttribute('aria-describedby',error.id);
      }
      if (!/^\+380\d{9}$/.test(normalizePhone(phone.value))) {
        error.textContent = 'Перевірте телефон: наприклад, +380 63 060 70 88.';
        phone.setAttribute('aria-invalid','true'); phone.focus(); return false;
      }
      error.textContent = ''; phone.removeAttribute('aria-invalid');
    }
    form.dataset.leadBusy = 'true';
    const label = button?.innerHTML;
    if (button) { button.disabled = true; button.textContent = 'Надсилаємо…'; }
    const pending = form.ownerDocument.createElement('p');
    pending.setAttribute('role', 'status');
    pending.textContent = 'Надсилаємо заявку. Не закривайте сторінку — введені дані збережено у формі.';
    form.append(pending);
    const slowTimer = setTimeout(() => {
      pending.textContent = 'Сервер запускається. Надсилання може тривати до хвилини. Не надсилайте заявку повторно.';
    }, 8000);
    try {
      const result = await send();
      if (!result) throw new Error('lead_not_accepted');
      showResult(form, true, message, result);
      return result;
    } catch { showResult(form, false, message); return false; }
    finally {
      clearTimeout(slowTimer);
      pending.remove();
      delete form.dataset.leadBusy;
      if (button) { button.disabled = false; button.innerHTML = label; }
    }
  }
  attribution();
  function protectForms(){
    for(const form of root.document?.querySelectorAll?.('form')||[]){
      if(!form.querySelector('[name="website"]')){
        const field=root.document.createElement('input');
        field.name='website';field.type='text';field.tabIndex=-1;field.autocomplete='off';
        field.setAttribute('aria-hidden','true');field.style.cssText='position:absolute;left:-10000px;width:1px;height:1px';
        form.append(field);
      }
      if(!form.querySelector('a[href="/privacy-policy.html"]')){
        const note=root.document.createElement('p');
        note.innerHTML='Надсилаючи заявку, ви погоджуєтеся на обробку даних відповідно до <a href="/privacy-policy.html">Політики конфіденційності</a>.';
        form.append(note);
      }
    }
  }
  if(root.document?.readyState==='loading')root.document.addEventListener('DOMContentLoaded',protectForms);
  else protectForms();
  root.AltcamLead = {normalizePhone, buildLeadPayload, post, showResult, submit, warmup, checkoutThread, rememberCheckoutThread, telegramContinueLink, leadReceipt, apiPayload, attribution};
  if (typeof module !== 'undefined' && module.exports) module.exports = root.AltcamLead;
})(typeof window !== 'undefined' ? window : globalThis);
