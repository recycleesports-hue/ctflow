"""Проверка интерфейса в браузере (Playwright): сквозной сценарий двух пользователей."""
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8000"
errors = []

def login(page, email):
    page.goto(BASE); page.fill("input[name=email]", email); page.fill("input[name=password]", "demo1234")
    page.click("#login-form button"); page.wait_for_selector("#app:not(.hidden)")

with sync_playwright() as p:
    b = p.chromium.launch()
    ctx_s = b.new_context(viewport={"width": 1280, "height": 800}); ps = ctx_s.new_page()
    ctx_p = b.new_context(viewport={"width": 1280, "height": 800}); pp = ctx_p.new_page()
    for pg in (ps, pp):
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    login(ps, "staff2@ct.local"); login(pp, "packer2@ct.local")
    # 1. создание заказа
    ps.click("#nav [data-view=orders]"); ps.click("#new-order")
    ps.fill("#f input[name=recipient]", "Учебная больница №3"); ps.fill("#f input[name=ship_by]", "2026-12-15")
    rows = ps.locator(".items-row")
    rows.nth(0).locator("input").nth(0).fill("Экспресс-тест на беременность"); rows.nth(0).locator("input").nth(1).fill("30")
    ps.click("#add-row"); rows.nth(1).locator("input").nth(0).fill("Экспресс-тест на скрытую кровь"); rows.nth(1).locator("input").nth(1).fill("10")
    ps.click("#f button.primary"); ps.wait_for_selector(".modal-bg.order")
    number = ps.locator(".modal-bg.order h3").first.inner_text().split(" ")[1]
    print("order:", number, "| чек-лист:", ps.locator(".checkrow").count(), "пунктов")
    ps.click("#close")
    # 2. постановка задачи исполнителю
    ps.click("#nav [data-view=tasks]"); ps.click("#new-task")
    ps.fill("#f input[name=title]", f"Скомплектовать заказ {number}")
    ps.select_option("#f select[name=assignee]", label="Орлов Максим Андреевич (Упаковщик)")
    ps.select_option("#f select[name=order]", label=f"{number} · Учебная больница №3")
    ps.select_option("#f select[name=prio]", "3"); ps.click("#f button.primary"); ps.wait_for_timeout(600)
    # 3. исполнитель получает уведомление и видит задачу
    pp.wait_for_timeout(800)
    print("бейдж уведомлений у исполнителя:", pp.locator("#badge").inner_text())
    pp.click("#nav [data-view=tasks]"); pp.wait_for_selector(".tcard"); print("задач у исполнителя:", pp.locator(".tcard").count())
    pp.locator(".tcard", has_text=number).click(); pp.click("[data-s=in_progress]"); pp.wait_for_timeout(500)
    # 4. обсуждение в связанном чате (реальное время)
    pp.click("#chat"); pp.wait_for_selector("#msg-input"); pp.fill("#msg-input", "Начинаю комплектацию"); pp.press("#msg-input", "Enter")
    ps.click("#nav [data-view=chats]"); ps.wait_for_selector(".chat-item"); ps.locator(".chat-item", has_text="Задача:").first.click()
    ps.wait_for_selector(".msg:not(.system)", timeout=5000); print("сообщение получено по WebSocket:", "Начинаю" in ps.locator("#msgs").inner_text())
    # 5. чек-лист у исполнителя и передача на проверку
    pp.click("#nav [data-view=orders]"); pp.wait_for_selector("tr.click"); pp.locator("tr.click", has_text=number).click(); pp.wait_for_selector(".checkrow")
    for i in range(pp.locator(".checkrow input").count()):
        pp.locator(".checkrow input").nth(i).check(); pp.wait_for_timeout(350)
    pp.wait_for_timeout(500); print("отмечено пунктов:", pp.locator(".checkrow.done").count(), "из", pp.locator(".checkrow").count())
    pp.click("[data-task]"); pp.click("[data-s=review]"); pp.wait_for_timeout(500)
    # 6. подтверждение сотрудником
    ps.click("#nav [data-view=tasks]"); ps.wait_for_selector(".tcard"); ps.locator(".tcard", has_text=number).click(); ps.click("[data-s=done]"); ps.wait_for_timeout(700); ps.click("#close")
    ps.click("#nav [data-view=orders]"); ps.wait_for_selector("tr.click"); print("статусы заказов:", ps.locator("tr.click .tag").all_inner_texts())
    b.close()
print("JS-ошибки:", errors or "нет")
assert not errors, errors
