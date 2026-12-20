from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

from bot.pipeline import manager_workflow as mw, supplier_requests as sr


def test_supplier_draft_selection_formats_and_removes_personal_data():
    order = SimpleNamespace(items=[
        {"id": "viatec-99-10036996", "quantity": 2, "name": "Customer private name", "price": 99999},
        {"id": "yugtorg-40769", "quantity": 3},
        {"id": "viatec-service", "type": "service", "quantity": 4},
    ])
    lines = mw.supplier_items(order, "viatec")
    assert lines == {"99-10036996": 2}
    body, keyboard = sr.preview(12, "viatec", lines)
    assert "+380443647720" in body and "Офіційний номер" in body
    mail, edit, site = (r[0] for r in keyboard.inline_keyboard)
    fields = parse_qs(urlsplit(mail.url).query)
    assert fields["to"] == ["viatec@viatec.ua"]
    assert "99-10036996 × 2" in fields["body"][0] and "40769" not in fields["body"][0]
    assert "Customer private name" not in body and "99999" not in body
    assert edit.callback_data == "inq:12:supedit:viatec"
    assert site.url == "https://viatec.ua/"


def test_structured_edit_does_not_replace_other_items_or_reuse_stale_quantities():
    original = {"01037": 2, "a-B": 1}
    assert sr.parse_edits("01037=3", original) == {"01037": 3, "a-B": 1}
    for text in ["a-B=0", "unknown=2", "01037=1\n01037=4", "01037=99999",
                 "01037=2\naddress: 10 Test Street", "01037=١"]:
        assert sr.parse_edits(text, original) is None
    saved = {"base": sr.fingerprint(original), "items": {"01037": 3, "a-B": 1}}
    assert sr.current_items(original, saved)["01037"] == 3
    changed = {"01037": 4, "a-B": 1}
    assert sr.current_items(changed, saved)["01037"] == 4


def test_long_draft_does_not_truncate_skus_or_attach_customer_data_to_url():
    lines = {f"sku-{i:02d}-product": 2 for i in range(22)}
    assert mw.format_supplier_items(lines)
    body, keyboard = sr.preview(1, "yugtorg", lines)
    assert "sku-21-product" in body
    assert "body" not in parse_qs(urlsplit(keyboard.inline_keyboard[0][0].url).query)
