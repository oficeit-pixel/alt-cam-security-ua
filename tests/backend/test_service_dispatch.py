from types import SimpleNamespace
from pathlib import Path
import pytest
from bot.pipeline.service_dispatch import new_sheet,create_pdf,validated,Sheet
from bot.pipeline import dispatch_state

DATA={'name':'Тестовий Клієнт','phone':'+380000000000','address':'Тестове місто, вул. Прикладна 12','object':'Приватний будинок','problem':'Потрібна діагностика домофона та камер','equipment':'COMMAX, модель не знаю','access':'немає','window':'субота після 10:00'}

def complete():
 s=new_sheet('1000','1000','web')
 for field,value in DATA.items():
  assert s.next_field()==field
  assert s.accept(value)
 return s

def test_fields_consent_and_lock():
 s=complete();assert s.next_field()=='consent';assert not s.accept('можливо');assert not s.ready();assert s.accept('ТАК');assert s.consent
 assert not s.ready();s.schedule='27.12.2026 10:00 (Київ)';s.selected=5;s.selected_chat=555;s.selected_label='Тестовий монтажник';assert s.ready()
 old=s.fingerprint();s.selected=6;assert old!=s.fingerprint();s.attempt=old;assert not s.ready()
 assert Sheet.restore(s.serialize())==s

def test_incomplete_and_bad_values():
 assert validated('phone','+38050') is None
 assert validated('address','Новосілки') is None
 assert validated('name','1234') is None
 assert validated('equipment','пароль: secret') is None
 assert validated('equipment','не знаю')=='не знаю'
 with pytest.raises(ValueError):new_sheet('NaN','1000','web')
 with pytest.raises(ValueError):new_sheet('1000','1000','unknown')
 s=complete();assert s.accept('ВИПРАВИТИ');assert not s.consent and not s.values

def test_pdf_unicode_and_no_early_render():
 s=complete()
 with pytest.raises(ValueError):create_pdf(999,s)
 s.accept('ТАК');s.selected=1;s.selected_chat=111;s.selected_label='Тестовий інженер';s.schedule='27.12.2026 10:00 (Київ)'
 raw=create_pdf(999,s);assert raw.startswith(b'%PDF') and len(raw)>10000

def test_no_feature_default():assert not dispatch_state.enabled()

@pytest.mark.asyncio
async def test_route_does_not_guess_phone(monkeypatch):
 async def no_web(*args):return None
 monkeypatch.setattr(dispatch_state.web_channels,'for_inquiry',no_web)
 q=SimpleNamespace(client_chat_id=None,client_tg_id=None,business_connection_id=None,source='site_lead',phone='+380000000000')
 assert await dispatch_state.route(None,q) is None
 q.client_chat_id=q.client_tg_id=100;assert await dispatch_state.route(None,q)=='telegram'
 q.business_connection_id='abc';assert await dispatch_state.route(None,q) is None

@pytest.mark.asyncio
async def test_web_answer_stays_in_same_inquiry(monkeypatch):
 s=new_sheet('1000','1000','web'); q=SimpleNamespace(id=999,status='taken'); log=[]
 async def load(session,i):assert i==999;return s
 async def add(session,i,kind,actor,text):assert i==999;log.append((kind,text))
 async def web(session,q):return object()
 monkeypatch.setattr(dispatch_state,'enabled',lambda:True)
 monkeypatch.setattr(dispatch_state,'load',load)
 monkeypatch.setattr(dispatch_state.service,'add_event',add)
 monkeypatch.setattr(dispatch_state.web_channels,'for_inquiry',web)
 assert await dispatch_state.web_answer(None,q,'Тестовий Клієнт')
 assert s.values['name']=='Тестовий Клієнт';assert any('телефон' in t.lower() for k,t in log if k=='web_owner')
 assert await dispatch_state.web_answer(None,q,'123') and 'phone' not in s.values
 q.status='closed';assert not await dispatch_state.web_answer(None,q,'+380000000000')

@pytest.mark.asyncio
async def test_verified_dispatch_single_send_and_stale_block(monkeypatch):
 from bot.handlers import service_dispatch as h
 from unittest.mock import AsyncMock
 s=complete();s.accept('так');s.selected=5;s.selected_chat=555;s.selected_label='Перевірений інженер';s.schedule='27.12.2026 10:00 (Київ)'
 q=SimpleNamespace(id=999,client_chat_id=123,taken_by=100,status='taken')
 class Session:
  async def __aenter__(self):return self
  async def __aexit__(self,*a):pass
  async def commit(self):pass
  async def refresh(self,*a,**kw):pass
 async def assigned(session,i,owner):return q if i==999 and owner==100 else None
 async def load(session,i):return s
 async def save(*a,**kw):pass
 async def roster(session):return [(5,555,'Перевірений інженер')]
 monkeypatch.setattr(h,'SessionLocal',Session);monkeypatch.setattr(h,'assigned',assigned);monkeypatch.setattr(h,'installers',roster)
 monkeypatch.setattr(h,'is_admin',lambda uid:uid==100);monkeypatch.setattr(h.ds,'enabled',lambda:True);monkeypatch.setattr(h.ds,'load',load);monkeypatch.setattr(h.ds,'save',save)
 bot=SimpleNamespace(send_document=AsyncMock());cb=SimpleNamespace(data='sd:999:send:bogus',from_user=SimpleNamespace(id=100),message=SimpleNamespace(chat=SimpleNamespace(id=100)),bot=bot,answer=AsyncMock())
 await h.panel(cb);bot.send_document.assert_not_awaited()
 cb.data='sd:999:send:'+s.fingerprint()
 async def changed_roster(session):return [(5,556,'Перевірений інженер')]
 monkeypatch.setattr(h,'installers',changed_roster);await h.panel(cb);bot.send_document.assert_not_awaited()
 monkeypatch.setattr(h,'installers',roster);await h.panel(cb);assert s.sent;assert bot.send_document.await_count==1;assert bot.send_document.await_args.args[0]==555;assert bot.send_document.await_args.kwargs['protect_content'] is True
 await h.panel(cb);assert bot.send_document.await_count==1

def test_deferred_fields_are_visible_but_never_bypass_identity_consent():
 from bot.pipeline.service_dispatch import DEFERRED, DEFERABLE
 s=new_sheet('1000','1000','web')
 assert not s.defer_current() and not s.accept('уточнити')
 for k,v in DATA.items():
  assert s.next_field()==k
  if k in DEFERABLE:assert s.accept('УТОЧНИТИ')
  else:assert s.accept(v)
 assert set(s.deferred_fields())==DEFERABLE and not s.missing()
 assert all(s.values[k]==DEFERRED for k in DEFERABLE)
 assert not s.consent and not s.ready();assert not s.defer_current();assert s.accept('ТАК')
 s.selected=1;s.selected_chat=111;s.selected_label='Тестовий інженер';s.schedule='Не погоджено. Інженер телефонує до виїзду.'
 assert s.ready() and create_pdf(999,s).startswith(b'%PDF')
