"""Схемы входных данных программного интерфейса (проверка с помощью Pydantic)."""
from datetime import date

from typing import Literal, Annotated

from pydantic import BaseModel, Field, StringConstraints

# Убираем пробелы по краям только у обычных текстовых полей, не у паролей.
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=255)]
ProductName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=300)]


class LoginIn(BaseModel):
    email: str
    password: str


class UserCreate(BaseModel):
    email: str = Field(max_length=255, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
    full_name: Name
    password: str = Field(min_length=6, max_length=100)
    role: str
    contract_type: Literal["employment", "civil"] = "employment"


class ChatCreate(BaseModel):
    kind: str = Field(pattern="^(direct|group)$")
    title: str | None = Field(default=None, max_length=200)
    member_ids: list[int]


class MessageIn(BaseModel):
    body: str = Field(min_length=1, max_length=4000)


class OrderItemIn(BaseModel):
    product_name: ProductName
    quantity: int = Field(gt=0, le=100000)


class OrderCreate(BaseModel):
    recipient: Title
    delivery_address: str | None = Field(default=None, max_length=500)
    ship_by: date
    items: list[OrderItemIn]


class OrderStatusIn(BaseModel):
    status: str


class ChecklistToggle(BaseModel):
    is_done: bool


class TaskCreate(BaseModel):
    title: Title
    description: str | None = None
    priority: int = Field(default=2, ge=1, le=3)
    assignee_id: int | None = None
    order_id: int | None = None
    due_date: date | None = None


class TaskUpdate(BaseModel):
    status: str | None = None
    assignee_id: int | None = None
