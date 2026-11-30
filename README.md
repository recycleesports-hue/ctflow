# CT-Flow: закрытый мессенджер с таск-трекером заказов

Прототип для практики: чаты, карточки заказов с чек-листом комплектации, задачи (Kanban),
уведомления в реальном времени, ролевой доступ. Все демонстрационные данные вымышленные.

## Состав
- `backend/app` – серверная часть (Python, FastAPI, SQLAlchemy, PostgreSQL)
- `frontend` – клиентская часть (HTML, CSS, JavaScript без сборки)
- `backend/tests` – автоматические тесты (pytest)
- `docker-compose.yml`, `nginx/` – развёртывание (не проверялось в среде разработки)

## Запуск без Docker
1. PostgreSQL 16: создать пользователя и базу `ctflow` (пароль `ctflow`) или задать `DATABASE_URL`.
2. `cd backend && pip install -r requirements.txt`
3. `python -m app.seed` – создать таблицы и демонстрационные данные в пустой базе (пароль всех учётных записей `demo1234`).
4. `python -m uvicorn app.main:app --port 8000`, открыть http://127.0.0.1:8000
5. Учётные записи: admin@ct.local, manager@ct.local, staff1@ct.local, staff2@ct.local, packer1@ct.local ...

## Тесты
Нужна база `ctflow_test` (тот же пользователь). `cd backend && python -m pytest -v`

## Запуск в Docker
`cp .env.example .env`, задать пароли, затем `docker compose up -d`. Для заполнения пустой базы: `docker compose exec backend python -m app.seed`. Открыть http://127.0.0.1.


## Важные замечания
- Повторный запуск `python -m app.seed` не удаляет данные. Команда с `--reset` удаляет все таблицы и создаёт их заново; использовать только в демонстрационной базе.
- Для постоянного ключа JWT задайте переменную `SECRET_KEY` (например, сгенерируйте значение командой `python -c "import secrets; print(secrets.token_hex(32))"`). Без неё при перезапуске сервера потребуется повторный вход. Для нескольких процессов нужен общий ключ.
- Демо-пароли и локальный HTTP предназначены только для учебного запуска. Для публикации необходимы отдельные пароли, HTTPS и более безопасное управление сессиями.
- `env_up.sh` рассчитан на Linux с PostgreSQL 16. На Windows можно использовать Docker или запускать сервер вручную.
- Для вспомогательных скриптов установите `pip install -r requirements-tools.txt`, затем `python -m playwright install chromium`. Для диаграмм дополнительно нужен Graphviz (`dot` в PATH).
- `docs/pytest_results.log` относится к исходной версии. Новые тесты необходимо запустить отдельно; старый лог не подтверждает текущую версию.
- Тесты удаляют таблицы в базе `ctflow_test`. 
