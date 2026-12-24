"""Service visit state machine. No ambient contact discovery, no inferred consent.
All persisted state is scoped to one inquiry; the manager must review the exact snapshot.
"""
from __future__ import annotations
import hashlib
import json
import re
from dataclasses import dataclass, field, asdict
from decimal import Decimal, InvalidOperation
from io import BytesIO
from pathlib import Path
from html import escape

FIELDS = (
    ('name', 'Ім’я клієнта', 'Як до вас звертатися?'),
    ('phone', 'Телефон', 'Вкажіть повний телефон для зв’язку з інженером, наприклад +380XXXXXXXXX.'),
    ('address', 'Адреса', 'Вкажіть населений пункт, вулицю, номер будинку/квартири або точний орієнтир, якщо номера немає.'),
    ('object', 'Тип об’єкта', 'Що це за об’єкт: приватний будинок, квартира, офіс чи інше?'),
    ('problem', 'Завдання та симптоми', 'Опишіть, що потрібно зробити та що саме не працює.'),
    ('equipment', 'Обладнання', 'Які марки/моделі обладнання встановлені? Якщо не знаєте, напишіть «не знаю».'),
    ('access', 'Доступ та умови', 'Чи є обмеження доступу, паркування, висотні роботи або інші важливі умови? Якщо немає, напишіть «немає». Паролі не надсилайте.'),
    ('window', 'Зручний час', 'Які дні та часовий проміжок вам зручні для виїзду? Це побажання, а не підтверджене бронювання.'),
)
LIMITS = {'name':100,'phone':32,'address':200,'object':100,'problem':500,'equipment':250,'access':220,'window':120}
LABELS = {key:title for key,title,_ in FIELDS}
QUESTIONS = {key:q for key,_,q in FIELDS}
MARKER = 'Лист виїзду №'
EVENT = 'service_dispatch_v1'


def clean(value, limit):
    if not isinstance(value, str): return None
    value = ' '.join(value.split())
    return value if 1 <= len(value) <= limit and not any(ord(c)<32 for c in value) else None


def phone(value):
    if not isinstance(value,str) or not re.fullmatch(r'\+?[0-9 ()-]{8,26}',value): return None
    digits=re.sub(r'[^0-9]','',value)
    if re.fullmatch(r'0[0-9]{9}',digits):return '+38'+digits
    if re.fullmatch(r'380[0-9]{9}',digits):return '+'+digits
    if not digits.startswith('380') and value.startswith('+') and 8<=len(digits)<=15 and digits[0]!='0':return '+'+digits
    return None


def amount(value):
    try:
        n=Decimal(str(value))
        if not n.is_finite() or not 0 <= n <= 100000 or n != n.quantize(Decimal('.01')):raise ValueError
        return f'{n:.2f}'
    except (InvalidOperation,ValueError,TypeError):raise ValueError('invalid_amount')


def validated(key,value):
    if key=='phone':return phone(value)
    s=clean(value,LIMITS.get(key,0))
    if not s or not any(c.isalpha() for c in s):return None
    if key=='name' and (len(s)<2 or any(c.isdigit() for c in s) or not all(c.isalpha() or c in " ’'-ʼ" for c in s)):return None
    if key in ('address','object','problem','window') and s.lower() in ('не знаю','невідомо','немає','не знаю адресу','потім','неизвестно'):return None
    if key=='address' and (len(s)<9 or (not any(c.isdigit() for c in s) and not re.search('орієнтир|без номера|ориентир',s,re.I))):return None
    if key=='problem' and len(s)<5:return None
    # Avoid sharing network/device passwords in free text.
    if re.search(r'(?i)\b(?:пароль|password|passcode|pin)\s*[:=]\s*\S+',s):return None
    return s


@dataclass
class Sheet:
    visit: str
    hourly: str
    values: dict = field(default_factory=dict)
    consent: bool = False
    route: str = ''
    prompt_message: int | None = None
    selected: int | None = None
    selected_chat: int | None = None
    selected_label: str = ''
    attempt: str = ''
    sent: bool = False
    schedule: str = ''
    def missing(self):return [k for k,_,_ in FIELDS if not validated(k,self.values.get(k))]
    def next_field(self):
        m=self.missing()
        return m[0] if m else ('consent' if not self.consent else None)
    def prompt(self):
        k=self.next_field()
        if k in QUESTIONS:return QUESTIONS[k]
        if k=='consent':
            details='\n'.join(f'{LABELS[k]}: {self.values[k]}' for k,_,_ in FIELDS)
            return (f'Перевірте дані заявки:\n{details}\n\nВиїзд: {self.visit} грн; робота: {self.hourly} грн/год. '
                    'Матеріали тільки за окремим погодженням. Якщо все правильно, і ви погоджуєтеся передати ці дані '
                    'обраному менеджером перевіреному інженеру для цього виїзду, напишіть «ТАК». '
                    'Якщо потрібно виправити, напишіть «ВИПРАВИТИ». Час виїзду ще не заброньовано.')
        return 'Дякуємо! Дані збережено. Менеджер перевірить заявку та узгодить виїзд.'
    def accept(self,text):
        k=self.next_field()
        if not k:return False
        if k=='consent':
            t=clean(text,30)
            if t and t.casefold() in ('так','да'):
                self.consent=True;return True
            if t and t.casefold() in ('виправити','исправить'):
                self.values={};self.consent=False;return True
            return False
        v=validated(k,text)
        if v is None:return False
        self.values[k]=v;return True
    def fingerprint(self):
        return hashlib.sha256(json.dumps([self.visit,self.hourly,self.values,self.consent,self.selected,self.selected_chat,self.selected_label,self.schedule],sort_keys=True,ensure_ascii=False).encode()).hexdigest()[:16]
    def ready(self):return not self.missing() and self.consent and self.selected is not None and self.selected_chat is not None and bool(self.schedule) and not self.attempt
    def serialize(self):
        raw=json.dumps(asdict(self),ensure_ascii=False,separators=(',',':'))
        if len(raw)>3900:raise ValueError('state_too_large')
        return raw
    @classmethod
    def restore(cls,raw):return cls(**json.loads(raw))


def new_sheet(visit,hourly,route):
    if route not in ('web','telegram'):raise ValueError('no_verified_route')
    return Sheet(amount(visit),amount(hourly),route=route)


def create_pdf(inquiry_id,sheet):
    if sheet.missing() or not sheet.consent or not sheet.selected_label or not sheet.schedule:raise ValueError('incomplete')
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    font='DispatchCarlito'
    if font not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont(font,str(Path(__file__).resolve().parent.parent/'assets'/'DispatchSans.ttf')))
    b=BytesIO();doc=SimpleDocTemplate(b,pagesize=A4,leftMargin=36,rightMargin=36,topMargin=32,bottomMargin=32,title=f'ALT-CAM · Лист виїзду №{inquiry_id}')
    sub=ParagraphStyle('dispatch',fontName=font,fontSize=11,leading=13.5,textColor=colors.HexColor('#1A1A1A'),spaceAfter=4,wordWrap='CJK')
    title=ParagraphStyle('dispatch_title',parent=sub,fontSize=19,leading=23,textColor=colors.HexColor('#F5C400'),spaceAfter=0)
    def p(v):return Paragraph(escape(str(v)),sub)
    banner=Table([[Paragraph('ALT-CAM SECURITY UA',title),Paragraph(f'№ {inquiry_id}',title)]],colWidths=[410,113]);banner.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,-1),colors.HexColor('#1A1A1A')),('TOPPADDING',(0,0),(-1,-1),12),('BOTTOMPADDING',(0,0),(-1,-1),12)]))
    data=[[p('Лист виїзду інженера'),p(f'Виконавець: {sheet.selected_label}')]]+[[p(LABELS[k]),p(sheet.values[k])] for k,_,_ in FIELDS]
    data += [[p('Узгоджений час менеджером'),p(sheet.schedule)],[p('Виїзд / година роботи'),p(f'{sheet.visit} грн / {sheet.hourly} грн')],[p('Згода клієнта'),p('Підтверджено у вихідному чаті; матеріали за окремим погодженням.')]]
    t=Table(data,colWidths=[126,397],repeatRows=1,hAlign='LEFT');t.setStyle(TableStyle([('VALIGN',(0,0),(-1,-1),'TOP'),('BACKGROUND',(0,0),(0,-1),colors.HexColor('#F0F0F0')),('GRID',(0,0),(-1,-1),.3,colors.HexColor('#D5D5D5')),('TOPPADDING',(0,0),(-1,-1),4)]))
    doc.build([banner,Spacer(1,10),t,Spacer(1,10),p('Прибуття: __________  Завершення: __________  Години: _________'),p('Матеріали / сума: __________________________________________________'),p('Діагностика / результат: ___________________________________________'),p('________________________________________________________________'),p('Разом за фактом: __________ грн   Оплата: __________'),Spacer(1,18),p('Підпис інженера: __________________  Підпис клієнта: __________________'),p('Конфіденційно: лише для виконання цього виїзду. Паролі не збираємо.')]);return b.getvalue()
