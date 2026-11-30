"""Политика доступа: разграничение прав по ролям."""

ADMIN, MANAGER, STAFF, PACKER = "admin", "manager", "staff", "packer"

TRANSITIONS = {
    "new": {"in_progress"},
    "in_progress": {"review"},
    "review": {"done", "in_progress"},
    "done": {"in_progress"},
}
ASSIGNEE_TRANSITIONS = {("new", "in_progress"), ("in_progress", "review")}


class AccessPolicy:
    """Чистые функции проверки прав (не обращаются к базе данных)."""

    @staticmethod
    def is_supervisor(user) -> bool:
        return user.role.code in (ADMIN, MANAGER)

    @staticmethod
    def can_manage_users(user) -> bool:
        return user.role.code == ADMIN

    @staticmethod
    def can_create_order(user) -> bool:
        return user.role.code in (ADMIN, MANAGER, STAFF)

    @staticmethod
    def can_create_task(user) -> bool:
        return user.role.code in (ADMIN, MANAGER, STAFF)

    @staticmethod
    def sees_everything(user) -> bool:
        """Администратор, руководитель и административный персонал видят все заказы и задачи."""
        return user.role.code != PACKER

    @staticmethod
    def can_change_status(user, task, new_status: str) -> bool:
        if new_status not in TRANSITIONS.get(task.status, set()):
            return False
        if user.role.code in (ADMIN, MANAGER, STAFF):
            return True
        return task.assignee_id == user.id and (task.status, new_status) in ASSIGNEE_TRANSITIONS
