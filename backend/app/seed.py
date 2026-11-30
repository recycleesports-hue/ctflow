"""Демонстрационные данные (все имена и организации вымышленные). Запуск: python -m app.seed"""
import asyncio
import argparse
from datetime import date, timedelta

from sqlalchemy import select

from . import db
from .initdb import init
from .models import Role, User
from .security import hash_password
from .services import ChatService, OrderService, Outbox, TaskService
from .schemas import ChatCreate, OrderCreate, OrderItemIn, TaskCreate

DEMO_PASSWORD = "demo1234"
PEOPLE = [
    ("admin@ct.local", "Администратор Системы", "admin", "employment"),
    ("manager@ct.local", "Петров Пётр Петрович", "manager", "employment"),
    ("staff1@ct.local", "Сидорова Анна Сергеевна", "staff", "employment"),
    ("staff2@ct.local", "Кузнецов Дмитрий Олегович", "staff", "employment"),
    ("packer1@ct.local", "Смирнова Елена Ивановна", "packer", "civil"),
    ("packer2@ct.local", "Орлов Максим Андреевич", "packer", "civil"),
    ("packer3@ct.local", "Волкова Ирина Павловна", "packer", "civil"),
]


async def seed(reset: bool = False) -> None:
    await init(reset=reset)
    async with db.SessionLocal() as s:
        # Не добавляем демо-данные в базу, в которой уже есть пользователи.
        if (await s.execute(select(User.id).limit(1))).first():
            print("В базе уже есть пользователи. Демо-данные не добавлены.")
            return
        roles = {r.code: r.id for r in (await s.execute(select(Role))).scalars()}
        for email, name, role, contract in PEOPLE:
            s.add(User(email=email, full_name=name, password_hash=hash_password(DEMO_PASSWORD),
                       role_id=roles[role], contract_type=contract))
        await s.flush()
        u = {x.email: x for x in (await s.execute(select(User))).scalars()}
        staff, mgr = u["staff1@ct.local"], u["manager@ct.local"]
        ob = Outbox()
        await ChatService.create(s, mgr, ChatCreate(kind="group", title="Общий чат", member_ids=[x.id for x in u.values()]))
        await ChatService.create(s, staff, ChatCreate(kind="direct", member_ids=[mgr.id]))
        today = date.today()
        o1 = await OrderService.create(s, ob, staff, OrderCreate(
            recipient="Тестовая клиника №1", delivery_address="г. Тестовск, ул. Учебная, 1", ship_by=today + timedelta(days=3),
            items=[OrderItemIn(product_name="Экспресс-тест на грипп А/В и COVID-19", quantity=50),
                   OrderItemIn(product_name="Экспресс-тест на тропонин I/T", quantity=20)]))
        await OrderService.create(s, ob, staff, OrderCreate(
            recipient="Демонстрационная лаборатория", delivery_address="г. Тестовск, пр. Опытный, 7", ship_by=today + timedelta(days=6),
            items=[OrderItemIn(product_name="Экспресс-тест на скрытую кровь", quantity=100)]))
        await TaskService.create(s, ob, staff, TaskCreate(
            title=f"Скомплектовать заказ {o1['number']}", description="Проверить количество тестов и комплектность перед отправкой.",
            priority=3, assignee_id=u["packer1@ct.local"].id, order_id=o1["id"], due_date=today + timedelta(days=2)))
        await TaskService.create(s, ob, mgr, TaskCreate(
            title="Подготовить сопроводительные документы на партию", priority=2, assignee_id=staff.id,
            due_date=today + timedelta(days=4)))
        await s.commit()
    print("Демонстрационные данные созданы. Пароль всех учётных записей:", DEMO_PASSWORD)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Заполнение базы демонстрационными данными")
    parser.add_argument("--reset", action="store_true", help="Удалить все существующие данные")
    asyncio.run(seed(parser.parse_args().reset))
