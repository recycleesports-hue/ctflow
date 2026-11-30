"""Сквозной пример на демонстрационных данных: запись результатов каждого шага (для отчёта)."""
import json, httpx
from pathlib import Path
B = "http://127.0.0.1:8000/api"
def tok(email):
    r = httpx.post(B + "/auth/login", json={"email": email, "password": "demo1234"}); r.raise_for_status()
    return {"Authorization": "Bearer " + r.json()["access_token"]}
staff, packer, mgr = tok("staff1@ct.local"), tok("packer2@ct.local"), tok("manager@ct.local")
users = {u["email"]: u["id"] for u in httpx.get(B + "/users", headers=staff).json()}
log = []
def step(n, who, action, result): log.append({"n": n, "who": who, "action": action, "result": result}); print(n, who, "|", action, "|", result)

o = httpx.post(B + "/orders", headers=staff, json={"recipient": "Городская клиника №5 (демо)", "delivery_address": "г. Тестовск, ул. Примерная, 12",
    "ship_by": "2026-12-20", "items": [{"product_name": "Экспресс-тест на грипп А/В и COVID-19", "quantity": 40},
                                       {"product_name": "Экспресс-тест на тропонин I/T", "quantity": 15}]}).json()
step(1, "Сотрудник (Сидорова А. С.)", "Создаёт карточку заказа", f"{o['number']}, статус «{o['status_name']}», пунктов чек-листа: {len(o['checklist']['items'])}")
t = httpx.post(B + "/tasks", headers=staff, json={"title": f"Скомплектовать заказ {o['number']}", "order_id": o["id"], "assignee_id": users["packer2@ct.local"],
    "priority": 3, "due_date": "2026-12-19", "description": "Проверить количество тестов и комплектность."}).json()
o2 = httpx.get(B + f"/orders/{o['id']}", headers=staff).json()
step(2, "Сотрудник (Сидорова А. С.)", "Ставит задачу упаковщику", f"задача №{t['id']}, создан связанный чат №{t['chat_id']}, статус заказа «{o2['status_name']}»")
n = httpx.get(B + "/notifications", headers=packer).json()
step(3, "Упаковщик (Орлов М. А.)", "Получает уведомление", f"«{n[0]['text']}»")
vis = httpx.get(B + "/tasks", headers=packer).json(); vis_o = httpx.get(B + "/orders", headers=packer).json()
step(4, "Упаковщик (Орлов М. А.)", "Просматривает свои задачи и заказы", f"видит задач: {len(vis)}, заказов: {len(vis_o)}")
r = httpx.patch(B + f"/tasks/{t['id']}", headers=packer, json={"status": "in_progress"}).json()
step(5, "Упаковщик (Орлов М. А.)", "Берёт задачу в работу", f"статус задачи «{r['status_name']}»")
m = httpx.post(B + f"/chats/{t['chat_id']}/messages", headers=packer, json={"body": "Начинаю комплектацию, не хватает одной упаковки расходников — докладываю из запаса."}).json()
step(6, "Упаковщик (Орлов М. А.)", "Пишет в связанный чат задачи", f"сообщение №{m['id']} сохранено вместе с задачей")
rr = httpx.patch(B + f"/tasks/{t['id']}", headers=packer, json={"status": "review"})
step(7, "Упаковщик (Орлов М. А.)", "Пытается передать задачу на проверку до заполнения чек-листа", f"отказ {rr.status_code}: {rr.json()['detail']}")
items = httpx.get(B + f"/orders/{o['id']}", headers=packer).json()["checklist"]["items"]
for it in items: httpx.patch(B + f"/checklist-items/{it['id']}", headers=packer, json={"is_done": True})
step(8, "Упаковщик (Орлов М. А.)", "Отмечает все пункты чек-листа", f"выполнено пунктов: {len(items)} из {len(items)}")
r = httpx.patch(B + f"/tasks/{t['id']}", headers=packer, json={"status": "review"}).json()
step(9, "Упаковщик (Орлов М. А.)", "Передаёт задачу на проверку", f"статус задачи «{r['status_name']}»")
rr = httpx.patch(B + f"/tasks/{t['id']}", headers=packer, json={"status": "done"})
step(10, "Упаковщик (Орлов М. А.)", "Пытается сам завершить задачу", f"отказ {rr.status_code}: {rr.json()['detail']}")
r = httpx.patch(B + f"/tasks/{t['id']}", headers=staff, json={"status": "done"}).json()
o3 = httpx.get(B + f"/orders/{o['id']}", headers=staff).json()
step(11, "Сотрудник (Сидорова А. С.)", "Принимает работу и завершает задачу", f"задача «{r['status_name']}», заказ «{o3['status_name']}»")
o4 = httpx.patch(B + f"/orders/{o['id']}/status", headers=staff, json={"status": "shipped"}).json()
step(12, "Сотрудник (Сидорова А. С.)", "Отмечает заказ отправленным", f"статус заказа «{o4['status_name']}»")
nn = httpx.get(B + "/notifications", headers=staff).json()
step(13, "Сотрудник (Сидорова А. С.)", "Получает уведомления о ходе работ", "; ".join(x["text"] for x in nn))
mg = httpx.get(B + f"/chats/{t['chat_id']}/messages", headers=mgr)
step(14, "Руководитель (Петров П. П.)", "Читает переписку по задаче без членства в чате", f"доступ {mg.status_code}, сообщений: {len(mg.json())}")
hist = httpx.get(B + f"/orders/{o['id']}", headers=staff).json()["history"]
print("--- ИСТОРИЯ ЗАКАЗА", len(hist))
for h in hist: print(h["by"], "|", h["field"], "|", h["old"], "->", h["new"])
with (Path(__file__).resolve().parent / "scenario.json").open("w", encoding="utf-8") as output:
    json.dump({"log": log, "history": hist, "order": o["number"]}, output, ensure_ascii=False, indent=1)
