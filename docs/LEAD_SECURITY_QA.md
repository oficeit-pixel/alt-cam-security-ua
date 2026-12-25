# Захист заявок ALT-CAM (25.12.2026)

## Аудит до змін

- Сайт на GitHub Pages, JSON API та бот на Render. Render middleware вже
  встановлював nosniff, X-Frame-Options, Referrer-Policy, Permissions-Policy та HSTS,
  але без CSP; заголовок Vary для авторизованого вебчату міг перезаписуватися.
- Форми через lead-payload.js -> /api/lead мають honeypot і idempotency key.
  Прямі legacy /site-lead та /api/orders не мали еквівалентного honeypot.
- AI/webchat/admin/lead застосовували різні лімітери; lead і analytics ділили
  один IP bucket, частина лімітерів не обмежувала кількість ключів. За проксі
  socket IP може бути адресою балансувальника.
- Telegram webhook вже перевіряє X-Telegram-Bot-Api-Secret-Token, отриманий
  через HMAC від BOT_TOKEN. Адмін API має підписані токени, webchat — окремий
  конфіденційний bearer. Не змінено webhook token, BOT_TOKEN чи формат сесій.
- Фото-кошторис на сайті не завантажує файли через HTTP; після заявки клієнт
  додає фото у Telegram. Quiz/portfolio зберігали file_id без перевірки байтів,
  загальний приватний бот пересилав фото менеджеру.
- Google Apps Script захищав пошту/Drive спільним секретом, але запис у таблицю
  був неавтентифікованим. Браузерний резервний webhook вимкнений у contacts.js
  (порожнє значення); існував код sendBeacon для його потенційного ввімкнення.
  Поточний Render зберігає заявку перед доставкою і повторює невдалі сповіщення.
- В репозиторії немає підтвердженої CDN-конфігурації для HTTP-заголовків Pages.
  Meta CSP не замінює HTTP CSP, HSTS або frame-ancestors.

## Що змінює цей патч

1. JSON API CSP: default-src/base-uri/frame-ancestors/form-action/object-src none;
   фіксація no-store для заявок, AI, адмін API і приватного вебчату; збереження Vary.
2. Спільний bounded limiter (до 10 000 ключів) з окремими bucket для
   lead/order, analytics, AI, всіх webchat шляхів і admin actions.
   Не вірить XFF від довільних адрес. Якщо підтверджено ingress CIDR,
   розбирає XFF справа наліво лише за довіреними проксі. Без конфігурації
   працює за socket IP, як раніше. Ліміти локальні для процесу; рестарт їх
   скидає. Multi-instance потребує спільного сховища або edge limiter.
3. Для public form: origin перевіряється за CORS policy; JSON only;
   legacy honeypot; максимальний HTTP body 256 KiB (існуючий).
   Turnstile інтегровано end-to-end: server вимагає токен після opt-in;
   браузер завантажує widget тільки після 403 challenge_required, далі той
   самий request_id і body, токен лише в окремому заголовку, не в БД/логах.
   Siteverify перевіряє success, expected action та hostname. Не приймає
   прострочені/повторно використані токени від Siteverify.
4. Telegram photo: до 8 MiB і 24 MP, JPEG/PNG/WebP, перевірка MIME для
   зображень-документів, сигнатури, декодування, обмеження download buffer,
   відхилення анімацій/битих файлів. Відмова просить надіслати фото повторно;
   прямий текстовий/телефонний шлях та PDF/інші документи не змінено.
   Telegram Business/WhatsApp не є HTTP upload endpoint цієї зміни.
5. Relay: серверний order_sheet містить секрет у HTTPS JSON. Code.gs перевіряє
   автентичність усіх записів до отримання lock і роботи з даними; не запускається
   автоматично від оновлення GitHub. Не використовувати цей secret у браузері.
   Видалено шлях до неавтентифікованого browser beacon. Замість нього —
   первинне durable CRM збереження, існуюча черга Telegram і ручні fallback CTA.
   Помилки доставки логують тільки тип, без upstream URL/секретів.

## Порядок введення у дію (без втрати лідів)

- Спочатку QA: dry run усіх форм, кошика, AI/manager chat, дзвінків, Telegram
  deep links і фото. Лише синтетичні контакти, окремі bot/DB.
- GitHub Pages: HTTP CSP/Permissions-Policy/Referrer-Policy встановити на
  реальному CDN/reverse proxy лише після підтвердження керування доменом.
  Спочатку CSP report-only; інвентаризація GA, external images, Vimeo/YouTube,
  contact widget, inline handlers, styles. Не переносити API CSP на весь сайт.
- Render: підтвердити effective ingress CIDRs та XFF chain за документацією
  і QA; не копіювати довільні CIDR чи довіряти першому XFF елементу.
  Встановити TRUSTED_PROXY_CIDRS тільки коли межі довіри перевірені.
  Перевірити IP limiter з двох мереж та spoofed XFF на ізольованому стенді.
- Cloudflare Turnstile Managed widget: дозволити фактичні домени сайту,
  налаштувати LEAD_TURNSTILE_SITEKEY (public) / LEAD_TURNSTILE_SECRET (secret).
  Спершу QA, потім frontend та backend; LEAD_TURNSTILE_REQUIRED=false
  за замовчуванням. Після підтвердження успішного challenge, відправки,
  повторного кліку, reset/retry і Fallback — увімкнути true. Старі версії
  front-end можуть не показати challenge; забезпечити час на оновлення кешів.
  У разі збою → вимкнути прапорець, повернути попередній deployment.
- Google Apps Script: перевірити актуальну версію deployment і script
  properties без виведення значень. Спершу розгорнути Render із новим
  authenticated order_sheet payload (стара Apps Script версія його прийме),
  потім оновити Apps Script. Перевірити лише synthetic order_sheet/deny на QA
  таблиці; production ролі/Drive/пошта не змінювати. Після rollout прямий
  браузерний webhook не активувати.
- Не стверджувати, що CDN чи CAPTCHA активні, доки це не підтверджено наживо.
  Жодної реальної заявки або повідомлення в цьому QA не створювати.

Джерела: офіційні [Render proxy/edge](https://render.com/articles/how-render-handles-ddos-attacks),
[Turnstile siteverify](https://developers.cloudflare.com/turnstile/get-started/server-side-validation/).
