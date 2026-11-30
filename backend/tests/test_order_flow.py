from .conftest import login

ORDER = {"recipient": "Клиника «Тестовая»", "delivery_address": "г. Тестовск, ул. Учебная, 1", "ship_by": "2026-11-20",
         "items": [{"product_name": "Экспресс-тест на грипп А/В и COVID-19", "quantity": 50},
                   {"product_name": "Экспресс-тест на тропонин I/T", "quantity": 20}]}


async def setup_order(client):
    hs = await login(client, "staff")
    users = {u["email"]: u["id"] for u in (await client.get("/api/users", headers=hs)).json()}
    order = (await client.post("/api/orders", json=ORDER, headers=hs)).json()
    task = (await client.post("/api/tasks", headers=hs, json={
        "title": f"Скомплектовать заказ {order['number']}", "order_id": order["id"],
        "assignee_id": users["packer1@ct.test"], "priority": 3, "due_date": "2026-11-19"})).json()
    return hs, users, order, task


async def test_order_creates_checklist_and_number(client):
    hs = await login(client, "staff")
    r = await client.post("/api/orders", json=ORDER, headers=hs)
    assert r.status_code == 201
    o = r.json()
    assert o["number"].startswith("ЗК-2026-") and o["status"] == "new"
    labels = [i["label"] for i in o["checklist"]["items"]]
    assert len(labels) == 2 + 3                       # по позиции на каждую позицию заказа + 3 стандартных
    assert any("Экспресс-тест на тропонин" in l and "20" in l for l in labels)


async def test_order_requires_items_and_positive_quantity(client):
    hs = await login(client, "staff")
    bad = dict(ORDER, items=[])
    assert (await client.post("/api/orders", json=bad, headers=hs)).status_code == 400
    bad = dict(ORDER, items=[{"product_name": "Тест", "quantity": 0}])
    assert (await client.post("/api/orders", json=bad, headers=hs)).status_code == 422


async def test_task_creates_linked_chat_and_notification(client):
    hs, users, order, task = await setup_order(client)
    hp = await login(client, "packer1")
    assert task["chat_id"] and task["order_number"] == order["number"]
    msgs = (await client.get(f"/api/chats/{task['chat_id']}/messages", headers=hp)).json()
    assert msgs and msgs[0]["is_system"] and order["number"] in msgs[0]["body"]
    notes = (await client.get("/api/notifications", headers=hp)).json()
    assert any(n["kind"] == "task.assigned" for n in notes)
    assert (await client.get(f"/api/orders/{order['id']}", headers=hs)).json()["status"] == "packing"


async def test_visibility_for_packers(client):
    hs, users, order, task = await setup_order(client)
    h1, h2 = await login(client, "packer1"), await login(client, "packer2")
    assert [t["id"] for t in (await client.get("/api/tasks", headers=h1)).json()] == [task["id"]]
    assert (await client.get("/api/tasks", headers=h2)).json() == []
    assert (await client.get(f"/api/orders/{order['id']}", headers=h1)).status_code == 200
    assert (await client.get(f"/api/orders/{order['id']}", headers=h2)).status_code == 404
    assert (await client.get(f"/api/chats/{task['chat_id']}/messages", headers=h2)).status_code == 403
    hm = await login(client, "manager")                  # руководитель видит чат задачи без членства
    assert (await client.get(f"/api/chats/{task['chat_id']}/messages", headers=hm)).status_code == 200


async def test_full_scenario_checklist_status_history(client):
    hs, users, order, task = await setup_order(client)
    hp = await login(client, "packer1")
    # исполнитель берёт задачу в работу и пишет в связанный чат
    r = await client.patch(f"/api/tasks/{task['id']}", json={"status": "in_progress"}, headers=hp)
    assert r.status_code == 200
    r = await client.post(f"/api/chats/{task['chat_id']}/messages", headers=hp,
                          json={"body": "Не хватает одной пипетки, докладываю из запаса"})
    assert r.status_code == 201
    # нельзя передать на проверку, пока чек-лист не заполнен
    r = await client.patch(f"/api/tasks/{task['id']}", json={"status": "review"}, headers=hp)
    assert r.status_code == 409
    items = (await client.get(f"/api/orders/{order['id']}", headers=hp)).json()["checklist"]["items"]
    for it in items:
        r = await client.patch(f"/api/checklist-items/{it['id']}", json={"is_done": True}, headers=hp)
        assert r.status_code == 200
    assert all(i["is_done"] for i in r.json()["checklist"]["items"])
    assert (await client.patch(f"/api/tasks/{task['id']}", json={"status": "review"}, headers=hp)).status_code == 200
    # исполнитель не может завершить задачу сам, это делает административный персонал
    assert (await client.patch(f"/api/tasks/{task['id']}", json={"status": "done"}, headers=hp)).status_code == 403
    assert (await client.patch(f"/api/tasks/{task['id']}", json={"status": "done"}, headers=hs)).status_code == 200
    detail = (await client.get(f"/api/orders/{order['id']}", headers=hs)).json()
    assert detail["status"] == "ready"
    # отправка возможна только для готового заказа
    assert (await client.patch(f"/api/orders/{order['id']}/status", json={"status": "shipped"}, headers=hs)).status_code == 200
    # уведомления постановщику и история изменений
    notes = (await client.get("/api/notifications", headers=hs)).json()
    kinds = {n["kind"] for n in notes}
    assert {"task.status", "checklist.done"} <= kinds
    fields = [h["field"] for h in detail["history"]]
    assert "статус" in fields and any(f.startswith("пункт") for f in fields)


async def test_invalid_status_transition(client):
    hs, users, order, task = await setup_order(client)
    r = await client.patch(f"/api/tasks/{task['id']}", json={"status": "done"}, headers=hs)
    assert r.status_code == 403
    assert (await client.patch(f"/api/orders/{order['id']}/status", json={"status": "shipped"}, headers=hs)).status_code == 409


async def test_order_cannot_skip_checklist(client):
    hs, users, order, task = await setup_order(client)
    r = await client.patch(f"/api/orders/{order['id']}/status", headers=hs,
                           json={"status": "ready"})
    assert r.status_code == 409


async def test_previous_packer_loses_chat_access(client):
    hs, users, order, task = await setup_order(client)
    hp = await login(client, "packer1")
    r = await client.patch(f"/api/tasks/{task['id']}", headers=hs,
                           json={"assignee_id": users["packer2@ct.test"]})
    assert r.status_code == 200
    r = await client.get(f"/api/chats/{task['chat_id']}/messages", headers=hp)
    assert r.status_code == 403


async def test_history_keeps_full_checklist_label(client):
    hs = await login(client, "staff")
    # Название максимальной длины не должно обрезаться в истории.
    name = "А" * 290 + "Б" * 10
    data = dict(ORDER, items=[{"product_name": name, "quantity": 100000}])
    r = await client.post("/api/orders", json=data, headers=hs)
    assert r.status_code == 201, r.text
    order = r.json()
    item = order["checklist"]["items"][0]
    expected = f"пункт «{item['label']}»"
    assert len(expected) > 120 and name in expected
    for done, old, new in [(True, "не выполнен", "выполнен"),
                           (False, "выполнен", "не выполнен")]:
        r = await client.patch(f"/api/checklist-items/{item['id']}",
                               json={"is_done": done}, headers=hs)
        assert r.status_code == 200, r.text
        detail = (await client.get(f"/api/orders/{order['id']}", headers=hs)).json()
        history = [h for h in detail["history"] if h["field"] == expected]
        assert history and history[-1]["old"] == old and history[-1]["new"] == new
