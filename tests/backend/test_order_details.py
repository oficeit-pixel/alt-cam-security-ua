from bot.pipeline import order_details as d


def test_existing_valid_details_are_not_requested_again():
    customer = {"name": "Марія Д’яченко", "phone": "+38 (050) 123-45-67"}
    assert d.needs(customer, {"type": "branch", "city": "Місто", "place": "Відділення №32: вул. Соборна, 10"}) == []
    assert d.needs(customer, {"type": "locker", "city": "Місто", "place": "Поштомат №20706: вул. Соборна, 10"}) == []


def test_incomplete_name_phone_and_postal_index_do_not_pass():
    result = d.needs({"name": "Марія К.", "phone": "+38050123456"},
                     {"type": "branch", "city": "Місто", "place": "м. Місто, 20706"})
    assert result == ["name", "phone", "branch"]
    assert d.pickup_number("20706", "branch", answer=True) is None
    assert d.pickup_number("вул. Соборна, 12", "branch", answer=True) is None


def test_structured_correction_preserves_non_delivery_fields():
    customer = {"email": "test@example.invalid"}
    delivery = {"type": "locker", "city": "Місто", "place_ref": "old", "other": True}
    assert d.apply_answer(customer, delivery, "locker", "Поштомат №20706")
    assert delivery["place"] == "Поштомат №20706" and delivery["place_ref"] == "" and delivery["other"]
    assert not d.apply_answer(customer, delivery, "branch", "12")
    assert d.apply_answer(customer, delivery, "phone", "0501234567")
    assert customer["phone"] == "+380501234567" and customer["email"] == "test@example.invalid"
