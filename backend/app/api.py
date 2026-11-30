"""Программный интерфейс: REST-маршруты и соединение WebSocket."""
import asyncio

from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from . import db
from .events import hub
from .models import User
from .schemas import (ChatCreate, ChecklistToggle, LoginIn, MessageIn, OrderCreate, OrderStatusIn,
                      TaskCreate, TaskUpdate, UserCreate)
from .security import decode_token
from .services import (AuthService, BadRequest, ChatService, Conflict, Forbidden, HistoryService, NotFound,
                       NotificationService, OrderService, Outbox, TaskService, UserService, user_dict)

router = APIRouter(prefix="/api")
bearer = HTTPBearer(auto_error=False)

ERRORS = {NotFound: 404, Forbidden: 403, Conflict: 409, BadRequest: 400}


async def current_user(cred: HTTPAuthorizationCredentials | None = Depends(bearer),
                       session: AsyncSession = Depends(db.get_session)) -> User:
    uid = decode_token(cred.credentials) if cred else None
    user = await session.get(User, uid) if uid else None
    if not user or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Требуется вход в систему")
    return user


async def run(session: AsyncSession, outbox: Outbox, coro):
    """Выполняет операцию, фиксирует транзакцию и только потом рассылает события."""
    try:
        result = await coro
        await session.commit()
    except tuple(ERRORS) as e:
        await session.rollback()
        raise HTTPException(ERRORS[type(e)], str(e))
    for users, event in outbox.items:
        await hub.publish(users, event)
    return result


# ----------------------------------------------------------- аутентификация и пользователи
@router.post("/auth/login")
async def login(data: LoginIn, session: AsyncSession = Depends(db.get_session)):
    try:
        return await AuthService.login(session, data.email, data.password)
    except Forbidden as e:
        raise HTTPException(401, str(e))


@router.get("/me")
async def me(user: User = Depends(current_user)):
    return user_dict(user)


@router.get("/users")
async def users(user: User = Depends(current_user), session: AsyncSession = Depends(db.get_session)):
    return await UserService.list_users(session)


@router.post("/users", status_code=201)
async def create_user(data: UserCreate, user: User = Depends(current_user),
                      session: AsyncSession = Depends(db.get_session)):
    return await run(session, Outbox(), UserService.create(session, user, data))


# ----------------------------------------------------------- чаты
@router.get("/chats")
async def chats(user: User = Depends(current_user), session: AsyncSession = Depends(db.get_session)):
    return await ChatService.list_for(session, user)


@router.post("/chats", status_code=201)
async def create_chat(data: ChatCreate, user: User = Depends(current_user),
                      session: AsyncSession = Depends(db.get_session)):
    return await run(session, Outbox(), ChatService.create(session, user, data))


@router.get("/chats/{chat_id}/messages")
async def messages(chat_id: int, before_id: int | None = None, user: User = Depends(current_user),
                   session: AsyncSession = Depends(db.get_session)):
    try:
        return await ChatService.messages(session, user, chat_id, before_id=before_id)
    except tuple(ERRORS) as e:
        raise HTTPException(ERRORS[type(e)], str(e))


@router.post("/chats/{chat_id}/messages", status_code=201)
async def send_message(chat_id: int, data: MessageIn, user: User = Depends(current_user),
                       session: AsyncSession = Depends(db.get_session)):
    ob = Outbox()
    return await run(session, ob, ChatService.send(session, ob, user, chat_id, data.body))


# ----------------------------------------------------------- заказы и чек-листы
@router.get("/orders")
async def orders(user: User = Depends(current_user), session: AsyncSession = Depends(db.get_session)):
    return await OrderService.list_for(session, user)


@router.post("/orders", status_code=201)
async def create_order(data: OrderCreate, user: User = Depends(current_user),
                       session: AsyncSession = Depends(db.get_session)):
    ob = Outbox()
    return await run(session, ob, OrderService.create(session, ob, user, data))


@router.get("/orders/{order_id}")
async def order(order_id: int, user: User = Depends(current_user), session: AsyncSession = Depends(db.get_session)):
    try:
        o = await OrderService.get_checked(session, user, order_id)
        return await OrderService.order_dict(session, o, detail=True)
    except tuple(ERRORS) as e:
        raise HTTPException(ERRORS[type(e)], str(e))


@router.patch("/orders/{order_id}/status")
async def order_status(order_id: int, data: OrderStatusIn, user: User = Depends(current_user),
                       session: AsyncSession = Depends(db.get_session)):
    ob = Outbox()
    return await run(session, ob, OrderService.set_status(session, ob, user, order_id, data.status))


@router.patch("/checklist-items/{item_id}")
async def toggle_item(item_id: int, data: ChecklistToggle, user: User = Depends(current_user),
                      session: AsyncSession = Depends(db.get_session)):
    ob = Outbox()
    return await run(session, ob, OrderService.toggle_item(session, ob, user, item_id, data.is_done))


# ----------------------------------------------------------- задачи
@router.get("/tasks")
async def tasks(user: User = Depends(current_user), session: AsyncSession = Depends(db.get_session)):
    return await TaskService.list_for(session, user)


@router.post("/tasks", status_code=201)
async def create_task(data: TaskCreate, user: User = Depends(current_user),
                      session: AsyncSession = Depends(db.get_session)):
    ob = Outbox()
    return await run(session, ob, TaskService.create(session, ob, user, data))


@router.patch("/tasks/{task_id}")
async def update_task(task_id: int, data: TaskUpdate, user: User = Depends(current_user),
                      session: AsyncSession = Depends(db.get_session)):
    ob = Outbox()
    return await run(session, ob, TaskService.update(session, ob, user, task_id, data))


@router.get("/tasks/{task_id}/history")
async def task_history(task_id: int, user: User = Depends(current_user),
                       session: AsyncSession = Depends(db.get_session)):
    try:
        await TaskService.get_checked(session, user, task_id)
    except NotFound as e:
        raise HTTPException(404, str(e))
    return await HistoryService.for_entity(session, "task", task_id)


# ----------------------------------------------------------- уведомления
@router.get("/notifications")
async def notifications(unread: bool = False, user: User = Depends(current_user),
                        session: AsyncSession = Depends(db.get_session)):
    return await NotificationService.list_for(session, user, unread)


@router.post("/notifications/{notification_id}/read")
async def read_notification(notification_id: int, user: User = Depends(current_user),
                            session: AsyncSession = Depends(db.get_session)):
    return await run(session, Outbox(), _mark(session, user, notification_id))


async def _mark(session, user, nid):
    await NotificationService.mark_read(session, user, nid)
    return {"ok": True}


# ----------------------------------------------------------- WebSocket
async def websocket_endpoint(ws: WebSocket, token: str):
    async with db.SessionLocal() as session:
        uid = decode_token(token)
        user = await session.get(User, uid) if uid else None
    if not user or not user.is_active:
        await ws.close(code=status.WS_1008_POLICY_VIOLATION)
        return
    await hub.connect(user.id, ws)
    try:
        while True:
            try:
                data = await asyncio.wait_for(ws.receive_json(), timeout=30)
            except asyncio.TimeoutError:
                data = None
            except ValueError:
                await ws.send_json({"type": "error", "detail": "Некорректный JSON"})
                continue
            # Проверяем, не истёк ли токен и не отключена ли учётная запись.
            async with db.SessionLocal() as session:
                active = await session.get(User, user.id)
                if decode_token(token) != user.id or not active or not active.is_active:
                    await ws.close(code=status.WS_1008_POLICY_VIOLATION)
                    return
            if data is None:
                continue
            if not isinstance(data, dict):
                await ws.send_json({"type": "error", "detail": "Ожидается объект JSON"})
                continue
            if data.get("type") == "message.send":
                if type(data.get("chat_id")) is not int or not isinstance(data.get("body"), str):
                    await ws.send_json({"type": "error", "detail": "Некорректные данные сообщения"})
                    continue
                async with db.SessionLocal() as session:
                    actor = await session.get(User, user.id)
                    if not actor or not actor.is_active:
                        await ws.close(code=status.WS_1008_POLICY_VIOLATION)
                        return
                    ob = Outbox()
                    try:
                        await ChatService.send(session, ob, actor, int(data["chat_id"]), data.get("body", ""))
                        await session.commit()
                    except tuple(ERRORS) as e:
                        await session.rollback()
                        await ws.send_json({"type": "error", "detail": str(e)})
                        continue
                for users_, event in ob.items:
                    await hub.publish(users_, event)
            elif data.get("type") == "ping":
                await ws.send_json({"type": "pong"})
    except WebSocketDisconnect:
        pass
    finally:
        hub.disconnect(user.id, ws)
