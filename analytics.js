(() => {
  'use strict';
  if (new URLSearchParams((location.hash || '').slice(1)).has('tgWebAppData') || new URLSearchParams(location.search).has('consultation')) return;
  if (/\/admin(?:\/|\.html|$)/.test(location.pathname)) return;
  const id = 'G-55NS10JRQV', key = 'altcam-analytics-consent';
  let enabled = false;
  const read = () => { try { return localStorage.getItem(key); } catch { return null; } };
  // First-touch attribution stays in this tab; no network request is made here.
  try {
    if(!sessionStorage.getItem('altcam-first-touch')){
      const p=new URLSearchParams(location.search), first={};
      for(const k of ['utm_source','utm_medium','utm_campaign','utm_term','utm_content'])first[k]=(p.get(k)||'').slice(0,200);
      try{const r=new URL(document.referrer);first.referrer=r.origin+r.pathname;}catch{first.referrer='';}
      sessionStorage.setItem('altcam-first-touch',JSON.stringify(first));
    }
  } catch {}
  window.altcamAnalyticsAllowed = () => enabled && read() === 'yes';
  function start() {
    if (enabled) return;
    enabled = true;
    window.dataLayer = window.dataLayer || [];
    window.gtag = function () { window.dataLayer.push(arguments); };
    window.gtag('consent', 'default', {analytics_storage:'granted',ad_storage:'denied',ad_user_data:'denied',ad_personalization:'denied'});
    window.gtag('js', new Date());
    const campaign = {};
    const query = new URLSearchParams(location.search);
    for (const [utm, field] of [['utm_source','campaign_source'],['utm_medium','campaign_medium'],['utm_campaign','campaign_name'],['utm_content','campaign_content']]) {
      const value = query.get(utm);
      if (value && /^[a-zA-Z0-9_-]{1,100}$/.test(value)) campaign[field] = value;
    }
    window.gtag('config', id, {send_page_view:false,allow_google_signals:false,allow_ad_personalization_signals:false,...campaign,...(query.get('debug_mode')==='1'?{debug_mode:true}:{})});
    window.gtag('event','page_view',{page_location:location.origin+location.pathname,page_title:document.title,page_referrer:document.referrer?new URL(document.referrer).origin:''});
    const script=document.createElement('script');script.async=true;
    script.src='https://www.googletagmanager.com/gtag/js?id='+id;document.head.append(script);
  }
  const names = {product_details:'view_item',add_to_cart:'add_to_cart',submit_lead:'generate_lead',submit_quiz:'generate_lead',submit_calculator:'generate_lead',checkout_completed:'generate_lead',consultation_sent:'generate_lead',widget_submit:'generate_lead',ai_chat_lead:'generate_lead',lead_fallback_shown:'lead_fallback_shown',click_phone:'contact_click',click_telegram:'contact_click',click_whatsapp:'contact_click',click_viber:'contact_click',price_request_started:'price_request'};
  const lastClick = new Map();
  const receiptKey='altcam-conversion-receipts-v1', receiptShape=/^(?:lead:[1-9]\d{0,17}|order:WEB-\d{8}-[A-F0-9]{6})$/;
  const acceptedReceipts=new Set();
  function firstReceipt(value) {
    if (typeof value !== 'string' || !receiptShape.test(value)) return false;
    try {
      const stored=JSON.parse(sessionStorage.getItem(receiptKey)||'[]');
      if (Array.isArray(stored)) for (const item of stored.slice(-200)) {
        if (typeof item==='string' && receiptShape.test(item)) acceptedReceipts.add(item);
      }
    } catch {}
    if (acceptedReceipts.has(value)) return false;
    acceptedReceipts.add(value);
    while(acceptedReceipts.size>200) acceptedReceipts.delete(acceptedReceipts.values().next().value);
    try { sessionStorage.setItem(receiptKey,JSON.stringify([...acceptedReceipts])); } catch {}
    return true;
  }
  window.altcamAnalytics = (event, data={}) => {
    if (!enabled || read() !== 'yes') return;
    const aliases={submit_lead:'form_submit',submit_quiz:'quiz_complete',submit_calculator:'calc_confirm',checkout_completed:'cart_submit',add_to_cart:'cart_add',consultation_sent:'form_submit',ai_chat_lead:'form_submit'};
    const direct=new Set(['click_phone','click_telegram','click_whatsapp','quiz_start','quiz_complete','calc_confirm','form_submit','cart_add','cart_submit','widget_open','widget_submit']);
    const canonical=aliases[event]||event;
    if(!names[event]&&!direct.has(canonical))return;
    if(names[event]==='generate_lead' && !firstReceipt(data.lead_receipt)) return;
    // A link can have both a local handler and the delegated click listener.
    if(canonical.startsWith('click_')){
      const now=Date.now();
      if(now-(lastClick.get(canonical)||0)<300)return;
      lastClick.set(canonical,now);
    }
    const params={page_location:location.origin+location.pathname};
    if (event.startsWith('click_')) params.method=event.slice(6);
    if (names[event]==='generate_lead') params.lead_type=({submit_lead:'contact',submit_quiz:'quiz',submit_calculator:'calculator',checkout_completed:'order',consultation_sent:'consultation',widget_submit:'widget',ai_chat_lead:'consultation'})[event];
    if (/^(?:yugtorg|viatec)-[\w-]+$/.test(String(data.id||''))) params.items=[{item_id:String(data.id)}];
    const legacy=direct.has(canonical)?canonical:names[event];
    window.gtag('event',legacy,params);
    // Keep existing funnel event names; send the recommended conversion only
    // from the successful producer events in names, not from generic form aliases.
    const recommended=names[event];
    if(recommended!==legacy&&(recommended==='generate_lead'||recommended==='contact_click')){
      window.gtag('event',recommended,params);
    }
  };
  function choose(value) {
    try { localStorage.setItem(key,value); } catch {}
    panel.hidden=true;
    if(value==='yes')start();
    else if(enabled){window.gtag('consent','update',{analytics_storage:'denied'});enabled=false;location.reload();}
  }
  document.addEventListener('click', event => {
    const anchor = event.target.closest?.('a[href]');
    if (!window.altcamAnalyticsAllowed() || !anchor) return;
    let url;
    try { url = new URL(anchor.href); } catch { return; }
    if(url.protocol==='tel:')window.altcamAnalytics('click_phone');
    else if(url.hostname==='t.me' && !/^\/(?:s\/)?altcam_security_ua(?:\/\d+)?\/?$/i.test(url.pathname))window.altcamAnalytics('click_telegram');
    else if(url.hostname==='wa.me'||url.hostname==='api.whatsapp.com')window.altcamAnalytics('click_whatsapp');
    if (url.hostname !== 't.me' || !/^\/(?:s\/)?altcam_security_ua(?:\/\d+)?\/?$/i.test(url.pathname)) return;
    window.gtag('event', 'telegram_channel_click', {
      page_location: location.origin + location.pathname,
      link_placement: anchor.dataset.channelCta === 'local_block' ? 'local_block' : 'other',
      transport_type: 'beacon'
    });
  });
  const style=document.createElement('style');style.textContent='.ga-consent{position:fixed;bottom:max(16px,env(safe-area-inset-bottom));left:16px;box-sizing:border-box;width:min(420px,calc(100% - 32px));max-height:calc(100dvh - 32px);overflow:auto;background:#202024;color:#fff;padding:18px;border:1px solid #fc0;border-radius:10px;z-index:9999;font:14px/1.5 Arial}.ga-consent[hidden]{display:none}.ga-consent button{margin:8px 8px 0 0;padding:9px;border:1px solid #fc0;background:#fc0;color:#111;cursor:pointer}.ga-consent a{color:#fc0}.ga-settings{position:fixed;bottom:4px;left:4px;z-index:9998;font:11px Arial}body:has(.ga-consent:not([hidden])) :is(.ga-settings,.cw,.calc-fab,.mobile-call,.messenger-dock,.aic-fab,.aic-offer,.aic-panel){display:none!important}';document.head.append(style);
  const panel=document.createElement('section');panel.className='ga-consent';panel.setAttribute('aria-label','Налаштування аналітики');
  panel.innerHTML='<p>Дозволити Google Analytics вимірювати відвідування та перегляди товарів? Це необов’язково. <a href="/privacy-policy.html">Конфіденційність</a></p><button type="button" data-yes>Дозволити</button><button type="button" data-no>Відхилити</button>';
  document.body.append(panel);panel.querySelector('[data-yes]').onclick=()=>choose('yes');panel.querySelector('[data-no]').onclick=()=>choose('no');
  const settings=document.createElement('button');settings.type='button';settings.className='ga-settings';settings.textContent='Налаштування cookies';settings.onclick=()=>{panel.hidden=false;};document.body.append(settings);
  panel.hidden=read()!==null;if(read()==='yes')start();
})();
