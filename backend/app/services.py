"""Бизнес-логика системы: сервисы работы с пользователями, чатами, заказами, задачами."""
import uuid
from datetime import date, datetime, timezone

from sqlalchemy import and_, exists, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from .access import AccessPolicy
from .models import (ChangeLog, Chat, ChatMember, Checklist, ChecklistItem, Message, Notification,
                     Order, OrderItem, Role, Task, User)
from .security import create_token, hash_password, verify_password

STATUS_RU = {"new": "Новая", "in_progress": "В работе", "review": "На проверке", "done": "Выполнена"}
ORDER_STATUS_RU = {"new": "Новый", "packing": "Комплектация", "ready": "Готов к отправке", "shipped": "Отправлен"}


class NotFound(Exception): pass
class Forbidden(Exception): pass
class Conflict(Exception): pass
class BadRequest(Exception): pass


class Outbox:
    """Накапливает события реального времени и отдаёт их после успешной записи в базу."""

    def __init__(self) -> None:
        self.items: list[tuple[set[int], dict]] = []

    def add(self, user_ids, event: dict) -> None:
        self.items.append((set(user_ids), event))


def iso(dt):
    return dt.isoformat() if dt else None


# ---------------------------------------------------------------- сериализация
def user_dict(u: User) -> dict:
    return {"id": u.id, "email": u.email, "full_name": u.full_name, "role": u.role.code,
            "role_name": u.role.name, "contract_type": u.contract_type, "is_active": u.is_active}


def message_dict(m: Message, sender_name: str | None = None) -> dict:
    return {"id": m.id, "chat_id": m.chat_id, "sender_id": m.sender_id, "sender_name": sender_name,
            "body": m.body, "is_system": m.is_system, "created_at": iso(m.created_at)}


def notification_dict(n: Notification) -> dict:
    return {"id": n.id, "kind": n.kind, "text": n.text, "task_id": n.task_id, "order_id": n.order_id,
            "is_read": n.is_read, "created_at": iso(n.created_at)}


class HistoryService:
    @staticmethod
    async def record(session, entity_type, entity_id, field, old, new, user_id) -> None:
        if str(old) == str(new):
            return
        session.add(ChangeLog(entity_type=entity_type, entity_id=entity_id, field=field,
                              old_value=None if old is None else str(old),
                              new_value=None if new is None else str(new), changed_by=user_id))

    @staticmethod
    async def for_entity(session, entity_type, entity_id) -> list[dict]:
        rows = (await session.execute(
            select(ChangeLog, User.full_name).join(User, User.id == ChangeLog.changed_by, isouter=True)
            .where(ChangeLog.entity_type == entity_type, ChangeLog.entity_id == entity_id)
            .order_by(ChangeLog.id))).all()
        return [{"id": c.id, "field": c.field, "old": c.old_value, "new": c.new_value,
                 "by": name, "at": iso(c.changed_at)} for c, name in rows]


class NotificationService:
    @staticmethod
    async def notify(session, outbox, user_id, kind, text, task_id=None, order_id=None) -> None:
        n = Notification(user_id=user_id, kind=kind, text=text, task_id=task_id, order_id=order_id)
        session.add(n)
        await session.flush()
        outbox.add({user_id}, {"type": "notification.new", "notification": notification_dict(n)})

    @staticmethod
    async def list_for(session, user, only_unread=False) -> list[dict]:
        q = select(Notification).where(Notification.user_id == user.id)
        if only_unread:
            q = q.where(Notification.is_read.is_(False))
        rows = (await session.execute(q.order_by(Notification.id.desc()).limit(100))).scalars().all()
        return [notification_dict(n) for n in rows]

    @staticmethod
    async def mark_read(session, user, notification_id: int) -> None:
        n = await session.get(Notification, notification_id)
        if not n or n.user_id != user.id:
            raise NotFound("Уведомление не найдено")
        n.is_read = True


class AuthService:
    @staticmethod
    async def login(session, email: str, password: str) -> dict:
        user = (await session.execute(select(User).where(User.email == email.lower()))).scalar_one_or_none()
        if not user or not user.is_active or not verify_password(password, user.password_hash):
            raise Forbidden("Неверный адрес электронной почты или пароль")
        return {"access_token": create_token(user.id), "token_type": "bearer", "user": user_dict(user)}


class UserService:
    @staticmethod
    async def list_users(session) -> list[dict]:
        rows = (await session.execute(select(User).order_by(User.full_name))).scalars().all()
        return [user_dict(u) for u in rows]

    @staticmethod
    async def create(session, actor, data) -> dict:
        if not AccessPolicy.can_manage_users(actor):
            raise Forbidden("Создавать учётные записи может только администратор")
        role = (await session.execute(select(Role).where(Role.code == data.role))).scalar_one_or_none()
        if not role:
            raise BadRequest("Неизвестная роль")
        exists_ = (await session.execute(select(User.id).where(User.email == data.email.lower()))).first()
        if exists_:
            raise Conflict("Пользователь с таким адресом уже существует")
        if len(data.password.encode()) > 72:
            raise BadRequest("Пароль слишком длинный для bcrypt")
        u = User(email=data.email.lower(), full_name=data.full_name, password_hash=hash_password(data.password),
                 role_id=role.id, contract_type=data.contract_type)
        session.add(u)
        await session.flush()
        await session.refresh(u, ["role"])
        return user_dict(u)


class ChatService:
    @staticmethod
    def can_read(user, chat: Chat) -> bool:
        if any(m.user_id == user.id for m in chat.members):
            return True
        return chat.kind == "task" and AccessPolicy.is_supervisor(user)

    @staticmethod
    async def get_checked(session, user, chat_id) -> Chat:
        chat = await session.get(Chat, chat_id)
        if not chat:
            raise NotFound("Чат не найден")
        if not ChatService.can_read(user, chat):
            raise Forbidden("Нет доступа к чату")
        return chat

    @staticmethod
    async def chat_dict(session, user, chat: Chat) -> dict:
        title = chat.title
        if chat.kind == "direct":
            other = next((m.user_id for m in chat.members if m.user_id != user.id), None)
            if other:
                title = (await session.get(User, other)).full_name
        last = (await session.execute(select(Message).where(Message.chat_id == chat.id)
                                      .order_by(Message.id.desc()).limit(1))).scalar_one_or_none()
        return {"id": chat.id, "kind": chat.kind, "title": title, "task_id": chat.task_id,
                "order_id": chat.order_id, "members": [m.user_id for m in chat.members],
                "last_message": last.body if last else None, "last_at": iso(last.created_at) if last else None}

    @staticmethod
    async def list_for(session, user) -> list[dict]:
        q = select(Chat).join(ChatMember, ChatMember.chat_id == Chat.id).where(ChatMember.user_id == user.id)
        chats = list((await session.execute(q)).scalars().unique().all())
        if AccessPolicy.is_supervisor(user):
            extra = (await session.execute(select(Chat).where(Chat.kind == "task"))).scalars().unique().all()
            have = {c.id for c in chats}
            chats += [c for c in extra if c.id not in have]
        out = [await ChatService.chat_dict(session, user, c) for c in chats]
        out.sort(key=lambda c: c["last_at"] or "", reverse=True)
        return out

    @staticmethod
    async def create(session, actor, data) -> dict:
        member_ids = set(data.member_ids) | {actor.id}
        found = (await session.execute(select(User.id).where(User.id.in_(member_ids)))).scalars().all()
        if len(found) != len(member_ids):
            raise BadRequest("Указан несуществующий участник")
        if data.kind == "direct":
            if len(member_ids) != 2:
                raise BadRequest("Личный чат создаётся ровно с одним собеседником")
            for c in (await session.execute(select(Chat).where(Chat.kind == "direct"))).scalars().unique().all():
                if {m.user_id for m in c.members} == member_ids:
                    return await ChatService.chat_dict(session, actor, c)
        chat = Chat(kind=data.kind, title=data.title, created_by=actor.id)
        chat.members = [ChatMember(user_id=uid) for uid in member_ids]
        session.add(chat)
        await session.flush()
        return await ChatService.chat_dict(session, actor, chat)

    @staticmethod
    async def messages(session, user, chat_id, limit=100, before_id=None) -> list[dict]:
        await ChatService.get_checked(session, user, chat_id)
        q = (select(Message, User.full_name).join(User, User.id == Message.sender_id)
             .where(Message.chat_id == chat_id))
        if before_id:
            q = q.where(Message.id < before_id)
        rows = (await session.execute(q.order_by(Message.id.desc()).limit(limit))).all()
        return [message_dict(m, name) for m, name in reversed(rows)]

    @staticmethod
    async def send(session, outbox, user, chat_id, body: str, system=False) -> dict:
        body = (body or "").strip()
        if not body:
            raise BadRequest("Сообщение не может быть пустым")
        if len(body) > 4000:
            raise BadRequest("Сообщение слишком длинное")
        chat = await ChatService.get_checked(session, user, chat_id)
        m = Message(chat_id=chat_id, sender_id=user.id, body=body, is_system=system)
        session.add(m)
        await session.flush()
        await session.refresh(m)
        data = message_dict(m, user.full_name)
        recipients = {mm.user_id for mm in chat.members}
        if chat.kind == "task":
            recipients |= {u for (u,) in (await session.execute(
                select(User.id).join(Role, Role.id == User.role_id).where(Role.code.in_(("admin", "manager"))))).all()}
        outbox.add(recipients, {"type": "message.new", "chat_id": chat_id, "message": data})
        return data


class OrderService:
    STANDARD_CHECKS = ["Расходные материалы по комплектации заказа вложены",
                       "Количество тестов каждой позиции проверено перед отправкой",
                       "Сопроводительные документы вложены"]

    @staticmethod
    def order_visible_to(user):
        if AccessPolicy.sees_everything(user):
            return None
        return exists().where(and_(Task.order_id == Order.id, Task.assignee_id == user.id))

    @staticmethod
    async def can_see(session, user, order: Order) -> bool:
        if AccessPolicy.sees_everything(user):
            return True
        return (await session.execute(select(Task.id).where(Task.order_id == order.id,
                                                            Task.assignee_id == user.id).limit(1))).first() is not None

    @staticmethod
    async def get_checked(session, user, order_id) -> Order:
        order = await session.get(Order, order_id)
        if not order or not await OrderService.can_see(session, user, order):
            raise NotFound("Заказ не найден")
        return order

    @staticmethod
    async def order_dict(session, order: Order, detail=False) -> dict:
        d = {"id": order.id, "number": order.number, "recipient": order.recipient,
             "delivery_address": order.delivery_address, "ship_by": order.ship_by.isoformat(),
             "status": order.status, "status_name": ORDER_STATUS_RU[order.status],
             "created_by": order.created_by, "created_at": iso(order.created_at),
             "items": [{"id": i.id, "product_name": i.product_name, "quantity": i.quantity} for i in order.items]}
        cl = order.checklist
        if cl:
            d["checklist"] = {"id": cl.id, "title": cl.title, "items": [
                {"id": i.id, "label": i.label, "is_done": i.is_done, "done_by": i.done_by,
                 "done_at": iso(i.done_at)} for i in cl.items]}
        if detail:
            tasks = (await session.execute(select(Task).where(Task.order_id == order.id).order_by(Task.id))).scalars().all()
            d["tasks"] = [await TaskService.task_dict(session, t) for t in tasks]
            d["history"] = await HistoryService.for_entity(session, "order", order.id)
            d["history"] += await HistoryService.for_entity(session, "checklist", order.id)
            d["history"].sort(key=lambda h: h["at"] or "")
        return d

    @staticmethod
    async def create(session, outbox, actor, data) -> dict:
        if not AccessPolicy.can_create_order(actor):
            raise Forbidden("Недостаточно прав для создания заказа")
        if not data.items:
            raise BadRequest("В заказе должна быть хотя бы одна позиция")
        order = Order(number="tmp-" + uuid.uuid4().hex[:10], recipient=data.recipient.strip(),
                      delivery_address=data.delivery_address, ship_by=data.ship_by, created_by=actor.id)
        order.items = [OrderItem(product_name=i.product_name.strip(), quantity=i.quantity) for i in data.items]
        session.add(order)
        await session.flush()
        order.number = f"ЗК-{order.ship_by.year}-{order.id:04d}"
        labels = [f"Упаковано: {i.product_name} × {i.quantity} шт." for i in order.items] + OrderService.STANDARD_CHECKS
        order.checklist = Checklist(title="Комплектация заказа",
                                    items=[ChecklistItem(position=n, label=l) for n, l in enumerate(labels, 1)])
        await session.flush()
        await HistoryService.record(session, "order", order.id, "создан", None, order.number, actor.id)
        return await OrderService.order_dict(session, order, detail=True)

    @staticmethod
    async def list_for(session, user) -> list[dict]:
        q = select(Order)
        cond = OrderService.order_visible_to(user)
        if cond is not None:
            q = q.where(cond)
        orders = (await session.execute(q.order_by(Order.ship_by, Order.id))).scalars().all()
        return [await OrderService.order_dict(session, o) for o in orders]

    @staticmethod
    async def set_status(session, outbox, actor, order_id, status) -> dict:
        if status not in ORDER_STATUS_RU:
            raise BadRequest("Неизвестный статус заказа")
        order = await OrderService.get_checked(session, actor, order_id)
        if not AccessPolicy.is_supervisor(actor) and actor.role.code != "staff":
            raise Forbidden("Недостаточно прав для изменения статуса заказа")
        if status == order.status:
            return await OrderService.order_dict(session, order, detail=True)
        # Отправленный заказ больше не меняем. Остальные статусы идут по порядку.
        transitions = {"new": {"packing"}, "packing": {"ready"},
                       "ready": {"packing", "shipped"}, "shipped": set()}
        if status not in transitions[order.status]:
            raise Conflict("Недопустимый переход статуса заказа")
        if status in ("ready", "shipped"):
            await OrderService.check_ready(session, order)
        await HistoryService.record(session, "order", order.id, "статус", ORDER_STATUS_RU[order.status],
                                    ORDER_STATUS_RU[status], actor.id)
        order.status = status
        await session.flush()
        return await OrderService.order_dict(session, order, detail=True)

    @staticmethod
    async def check_ready(session, order):
        # Готовность заказа зависит и от чек-листа, и от всех связанных задач.
        if not order.checklist or not all(i.is_done for i in order.checklist.items):
            raise Conflict("Чек-лист комплектации заполнен не полностью")
        tasks = (await session.execute(select(Task).where(Task.order_id == order.id))).scalars().all()
        if any(t.status != "done" for t in tasks):
            raise Conflict("Не все задачи по заказу завершены")

    @staticmethod
    async def toggle_item(session, outbox, actor, item_id, done: bool) -> dict:
        item = await session.get(ChecklistItem, item_id)
        if not item:
            raise NotFound("Пункт чек-листа не найден")
        checklist = await session.get(Checklist, item.checklist_id)
        order = await OrderService.get_checked(session, actor, checklist.order_id)
        if order.status == "shipped":
            raise Conflict("Отправленный заказ нельзя изменить")
        if not done and order.status == "ready":
            raise Conflict("Сначала верните заказ в комплектацию")
        if item.is_done == done:
            return await OrderService.order_dict(session, order, detail=True)
        await HistoryService.record(session, "checklist", order.id, f"пункт «{item.label}»",
                                    "выполнен" if not done else "не выполнен",
                                    "выполнен" if done else "не выполнен", actor.id)
        item.is_done = done
        item.done_by = actor.id if done else None
        item.done_at = datetime.now(timezone.utc) if done else None
        await session.flush()
        await session.refresh(checklist, ["items"])
        involved = {order.created_by}
        tasks = (await session.execute(select(Task).where(Task.order_id == order.id))).scalars().all()
        for t in tasks:
            involved |= {t.created_by, t.assignee_id} - {None}
        outbox.add(involved, {"type": "checklist.updated", "order_id": order.id})
        if done and all(i.is_done for i in checklist.items):
            for t in tasks:
                if t.created_by != actor.id:
                    await NotificationService.notify(session, outbox, t.created_by, "checklist.done",
                                                     f"Чек-лист заказа {order.number} выполнен полностью",
                                                     task_id=t.id, order_id=order.id)
        return await OrderService.order_dict(session, order, detail=True)


class TaskService:
    @staticmethod
    async def task_dict(session, t: Task) -> dict:
        names = {}
        for uid in {t.assignee_id, t.created_by} - {None}:
            names[uid] = (await session.get(User, uid)).full_name
        chat = (await session.execute(select(Chat.id).where(Chat.task_id == t.id))).scalar_one_or_none()
        order_number = None
        if t.order_id:
            order_number = (await session.get(Order, t.order_id)).number
        return {"id": t.id, "title": t.title, "description": t.description, "status": t.status,
                "status_name": STATUS_RU[t.status], "priority": t.priority, "assignee_id": t.assignee_id,
                "assignee_name": names.get(t.assignee_id), "created_by": t.created_by,
                "created_by_name": names.get(t.created_by), "order_id": t.order_id, "order_number": order_number,
                "due_date": t.due_date.isoformat() if t.due_date else None, "chat_id": chat,
                "created_at": iso(t.created_at), "updated_at": iso(t.updated_at)}

    @staticmethod
    async def get_checked(session, user, task_id) -> Task:
        t = await session.get(Task, task_id)
        if not t or (not AccessPolicy.sees_everything(user) and t.assignee_id != user.id):
            raise NotFound("Задача не найдена")
        return t

    @staticmethod
    async def create(session, outbox, actor, data) -> dict:
        if not AccessPolicy.can_create_task(actor):
            raise Forbidden("Недостаточно прав для постановки задач")
        assignee = await session.get(User, data.assignee_id) if data.assignee_id else None
        if data.assignee_id and (not assignee or not assignee.is_active):
            raise BadRequest("Исполнитель не найден")
        order = await session.get(Order, data.order_id) if data.order_id else None
        if data.order_id and not order:
            raise BadRequest("Заказ не найден")
        if order and order.status in ("ready", "shipped"):
            raise Conflict("Нельзя добавить задачу к готовому или отправленному заказу")
        t = Task(title=data.title.strip(), description=data.description, priority=data.priority,
                 assignee_id=data.assignee_id, created_by=actor.id, order_id=data.order_id, due_date=data.due_date)
        session.add(t)
        await session.flush()
        members = {actor.id} | ({assignee.id} if assignee else set())
        chat = Chat(kind="task", title=f"Задача: {t.title}"[:200], task_id=t.id, order_id=t.order_id, created_by=actor.id)
        chat.members = [ChatMember(user_id=u) for u in members]
        session.add(chat)
        await session.flush()
        await HistoryService.record(session, "task", t.id, "создана", None, t.title, actor.id)
        intro = "Создана задача" + (f" по заказу {order.number}" if order else "") + f": {t.title}."
        await ChatService.send(session, outbox, actor, chat.id, intro, system=True)
        if order and order.status == "new":
            await HistoryService.record(session, "order", order.id, "статус", ORDER_STATUS_RU["new"],
                                        ORDER_STATUS_RU["packing"], actor.id)
            order.status = "packing"
        if assignee and assignee.id != actor.id:
            await NotificationService.notify(session, outbox, assignee.id, "task.assigned",
                                             f"Вам назначена задача: {t.title}", task_id=t.id, order_id=t.order_id)
        d = await TaskService.task_dict(session, t)
        outbox.add({actor.id} | ({assignee.id} if assignee else set()), {"type": "task.updated", "task": d})
        return d

    @staticmethod
    async def list_for(session, user) -> list[dict]:
        q = select(Task)
        if not AccessPolicy.sees_everything(user):
            q = q.where(Task.assignee_id == user.id)
        rows = (await session.execute(q.order_by(Task.priority.desc(), Task.due_date, Task.id))).scalars().all()
        return [await TaskService.task_dict(session, t) for t in rows]

    @staticmethod
    async def update(session, outbox, actor, task_id, data) -> dict:
        t = await TaskService.get_checked(session, actor, task_id)
        if t.order_id:
            order = await session.get(Order, t.order_id)
            if order.status == "shipped":
                raise Conflict("Отправленный заказ нельзя изменить")
        if data.status and data.status != t.status:
            if data.status not in STATUS_RU:
                raise BadRequest("Неизвестный статус задачи")
            if not AccessPolicy.can_change_status(actor, t, data.status):
                raise Forbidden("Недопустимый переход статуса или недостаточно прав")
            if t.order_id and data.status in ("review", "done"):
                order = await session.get(Order, t.order_id)
                if order.checklist and not all(i.is_done for i in order.checklist.items):
                    raise Conflict("Нельзя передать задачу на проверку: чек-лист комплектации заполнен не полностью")
            await HistoryService.record(session, "task", t.id, "статус", STATUS_RU[t.status], STATUS_RU[data.status], actor.id)
            old_ru, t.status = STATUS_RU[t.status], data.status
            if t.order_id:
                order = await session.get(Order, t.order_id)
                new_order_status = {"in_progress": "packing", "done": "ready"}.get(t.status)
                if new_order_status == "ready":
                    await session.flush()
                    linked = (await session.execute(select(Task).where(Task.order_id == order.id))).scalars().all()
                    if any(task.status != "done" for task in linked):
                        new_order_status = None
                if new_order_status and order.status in ("new", "packing", "ready") and order.status != new_order_status:
                    await HistoryService.record(session, "order", order.id, "статус", ORDER_STATUS_RU[order.status],
                                                ORDER_STATUS_RU[new_order_status], actor.id)
                    order.status = new_order_status
            for uid in ({t.created_by, t.assignee_id} - {None, actor.id}):
                await NotificationService.notify(session, outbox, uid, "task.status",
                                                 f"Задача «{t.title}»: {old_ru} → {STATUS_RU[t.status]}",
                                                 task_id=t.id, order_id=t.order_id)
        if data.assignee_id is not None and data.assignee_id != t.assignee_id:
            if not AccessPolicy.can_create_task(actor):
                raise Forbidden("Недостаточно прав для смены исполнителя")
            new = await session.get(User, data.assignee_id)
            if not new or not new.is_active:
                raise BadRequest("Исполнитель не найден")
            await HistoryService.record(session, "task", t.id, "исполнитель", t.assignee_id, new.id, actor.id)
            previous_id = t.assignee_id
            t.assignee_id = new.id
            chat = (await session.execute(select(Chat).where(Chat.task_id == t.id))).scalar_one_or_none()
            if chat:
                # Автор задачи остаётся в чате, прежний исполнитель — нет.
                if previous_id != t.created_by:
                    chat.members[:] = [m for m in chat.members if m.user_id != previous_id]
                if all(m.user_id != new.id for m in chat.members):
                    chat.members.append(ChatMember(user_id=new.id))
            await NotificationService.notify(session, outbox, new.id, "task.assigned",
                                             f"Вам назначена задача: {t.title}", task_id=t.id, order_id=t.order_id)
        await session.flush()
        await session.refresh(t)
        d = await TaskService.task_dict(session, t)
        outbox.add({t.created_by, t.assignee_id} - {None}, {"type": "task.updated", "task": d})
        return d
