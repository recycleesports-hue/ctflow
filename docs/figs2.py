import subprocess, sys, textwrap
from pathlib import Path

DOCS_DIR = Path(__file__).resolve().parent
IMG_DIR = DOCS_DIR / 'img'
IMG_DIR.mkdir(exist_ok=True)
sys.path.insert(0, str(DOCS_DIR.parent / 'backend'))
import matplotlib; matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch
plt.rcParams['font.family'] = 'Liberation Serif'
F = 'Liberation Serif'
from app.models import Base

def dot(name, src):
    open(str(IMG_DIR / f'{name}.dot'), 'w', encoding='utf8').write(src)
    subprocess.run(['dot', '-Tpng', '-Gdpi=200', str(IMG_DIR / f'{name}.dot'), '-o', str(IMG_DIR / f'{name}.png')], check=True)

# ---------- ER из метаданных SQLAlchemy ----------
def er_part(name, tables, rankdir='LR'):
    nodes, es, seen = [], [], set()
    for t in Base.metadata.sorted_tables:
        if t.name not in tables: continue
        rows = []
        for c in t.columns:
            mark = ('PK ' if c.primary_key else '') + ('FK ' if c.foreign_keys else '')
            typ = str(c.type).replace('VARCHAR', 'varchar').replace('INTEGER', 'int').replace('BIGINT', 'bigint') \
                .replace('BOOLEAN', 'bool').replace('DATETIME', 'timestamptz').replace('TEXT', 'text').replace('DATE', 'date')
            rows.append(f'{mark}{c.name}: {typ}')
            for fk in c.foreign_keys:
                a = fk.column.table.name
                if a in tables and (a, t.name, c.name) not in seen:
                    seen.add((a, t.name, c.name))
                    es.append(f'{a} -> {t.name} [taillabel="1", headlabel="N", labelfontsize=12, labeldistance=1.7];')
        label = '{' + t.name + '|' + '\\l'.join(rows) + '\\l}'
        nodes.append(f'{t.name} [label="{label}"];')
    dot(name, f'''digraph G {{
rankdir={rankdir}; nodesep=0.35; ranksep=0.8; bgcolor="white";
node [shape=record, fontname="{F}", fontsize=16, penwidth=1.3];
edge [fontname="{F}", penwidth=1.1, arrowhead=none, color="#444444"];
{chr(10).join(nodes)}
{chr(10).join(es)}
}}''')

def er():
    er_part('er_chat', {'roles', 'users', 'chats', 'chat_members', 'messages'}, 'TB')
    er_part('er_orders', {'users', 'orders', 'order_items', 'checklists', 'checklist_items', 'tasks'}, 'TB')
    er_part('er_aux', {'users', 'tasks', 'orders', 'notifications', 'change_log'}, 'TB')

# ---------- архитектура ----------
def arch():
    dot('arch2', f'''digraph G {{
rankdir=TB; nodesep=0.4; ranksep=0.5; bgcolor="white"; newrank=true;
node [shape=box, style="rounded", fontname="{F}", fontsize=20, penwidth=1.5, margin="0.2,0.12"];
edge [fontname="{F}", fontsize=17, penwidth=1.4];
ui [label="Клиент (браузер)\\nинтерфейс, REST-клиент,\\nWebSocket-клиент"];
nginx [label="nginx\\nHTTPS, статические файлы,\\nпроксирование /api и /ws"];
subgraph cluster_s {{ label="Серверная часть (FastAPI)"; fontname="{F}"; fontsize=19; style="dashed"; penwidth=1.4;
  api [label="Слой представления\\nREST-маршруты, WebSocket,\\nпроверка токена"];
  svc [label="Слой бизнес-логики\\nсервисы + политика доступа"];
  hub [label="Диспетчер\\nсобытий"];
  orm [label="Слой данных\\nSQLAlchemy"];
}}
db [label="PostgreSQL", shape=cylinder, style=""];
redis [label="Redis (развитие)", style="rounded,dashed"];
ui -> nginx [label=" HTTPS / WSS"]; nginx -> api [label=" HTTP / WS"]; api -> svc;
svc -> orm; svc -> hub [label=" события"]; orm -> db [label=" SQL"];
hub -> api [label=" push", style=dashed, constraint=false]; hub -> redis [style=dashed, arrowhead=none];
{{rank=same; hub; orm}}
}}''')

# ---------- компоненты ----------
def components():
    dot('components', f'''digraph G {{
rankdir=TB; nodesep=0.35; ranksep=0.55; bgcolor="white";
node [shape=component, fontname="{F}", fontsize=19, penwidth=1.4, margin="0.2,0.1"];
edge [fontname="{F}", fontsize=16, penwidth=1.3];
subgraph cluster_f {{ label="frontend"; fontname="{F}"; fontsize=19; style="dashed";
  f1 [label="Представления:\\nчаты, заказы, задачи,\\nуведомления, пользователи"]; f2 [label="Клиент REST\\nи WebSocket"];
}}
subgraph cluster_b {{ label="backend"; fontname="{F}"; fontsize=19; style="dashed";
  b1 [label="api.py\\nREST и WebSocket"]; b2 [label="schemas.py\\nпроверка данных"]; b3 [label="services.py\\nбизнес-логика"];
  b4 [label="access.py\\nправа доступа"]; b5 [label="security.py\\nпароли, токены"]; b6 [label="events.py\\nдиспетчер событий"];
  b7 [label="models.py + db.py\\nмодель данных"];
}}
pg [label="PostgreSQL", shape=cylinder];
f1 -> f2; f2 -> b1 [label=" HTTP, WS"];
b1 -> b2; b1 -> b3; b1 -> b5; b3 -> b4; b3 -> b6; b3 -> b7; b7 -> pg [label=" SQL"];
}}''')

# ---------- диаграмма классов предметной области ----------
def classes_domain():
    def cls(name, attrs, methods=''):
        a = '\\l'.join(attrs) + '\\l'
        m = ('|' + '\\l'.join(methods) + '\\l') if methods else ''
        return f'{name} [label="{{{name}|{a}{m}}}"];'
    nodes = [
     cls('Role', ['id: int', 'code: str', 'name: str']),
     cls('User', ['id: int', 'email: str', 'full_name: str', 'password_hash: str', 'contract_type: str', 'is_active: bool']),
     cls('Chat', ['id: int', 'kind: str', 'title: str', 'order_id: int', 'task_id: int']),
     cls('ChatMember', ['chat_id: int', 'user_id: int', 'joined_at: datetime']),
     cls('Message', ['id: int', 'body: str', 'is_system: bool', 'created_at: datetime']),
     cls('Order', ['id: int', 'number: str', 'recipient: str', 'delivery_address: str', 'ship_by: date', 'status: str']),
     cls('OrderItem', ['id: int', 'product_name: str', 'quantity: int']),
     cls('Checklist', ['id: int', 'title: str']),
     cls('ChecklistItem', ['id: int', 'position: int', 'label: str', 'is_done: bool', 'done_at: datetime']),
     cls('Task', ['id: int', 'title: str', 'description: str', 'status: str', 'priority: int', 'due_date: date']),
     cls('Notification', ['id: int', 'kind: str', 'text: str', 'is_read: bool']),
     cls('ChangeLog', ['id: int', 'entity_type: str', 'entity_id: int', 'field: str', 'old_value: str', 'new_value: str', 'changed_at: datetime']),
    ]
    edges = [('Role','User','1','0..*','имеет роль'), ('User','ChatMember','1','0..*',''), ('Chat','ChatMember','1','2..*','участники'),
             ('Chat','Message','1','0..*',''), ('User','Message','1','0..*','отправитель'),
             ('Order','OrderItem','1','1..*','позиции'), ('Order','Checklist','1','1','чек-лист'), ('Checklist','ChecklistItem','1','1..*',''),
             ('Order','Task','0..1','0..*','по заказу'), ('User','Task','1','0..*','исполнитель'),
             ('Task','Chat','0..1','1','связанный чат'), ('Order','Chat','0..1','0..*',''),
             ('User','Notification','1','0..*',''), ('User','ChangeLog','1','0..*','автор изменения')]
    es = '\n'.join(f'{a} -> {b} [taillabel="{ta}", headlabel="{tb}", label="{lb}", labelfontsize=11, fontsize=11];' for a,b,ta,tb,lb in edges)
    dot('classes_domain', f'''digraph G {{
rankdir=TB; nodesep=0.35; ranksep=0.7; bgcolor="white";
node [shape=record, fontname="{F}", fontsize=15, penwidth=1.2];
edge [fontname="{F}", arrowhead=none, penwidth=1.0, color="#444444", labeldistance=1.8];
{chr(10).join(nodes)}
{es}
}}''')

# ---------- диаграмма классов сервисного слоя ----------
def classes_services():
    def cls(name, methods, attrs=None):
        a = ('\\l'.join(attrs) + '\\l|') if attrs else ''
        return f'{name} [label="{{{name}|{a}' + '\\l'.join(methods) + '\\l}"];'
    nodes = [
     cls('AccessPolicy', ['is_supervisor(user)', 'can_create_order(user)', 'can_create_task(user)', 'sees_everything(user)', 'can_change_status(user, task, new)']),
     cls('AuthService', ['login(email, password)']),
     cls('UserService', ['list_users()', 'create(actor, data)']),
     cls('ChatService', ['can_read(user, chat)', 'list_for(user)', 'create(actor, data)', 'messages(user, chat_id)', 'send(user, chat_id, body)']),
     cls('OrderService', ['create(actor, data)', 'list_for(user)', 'get_checked(user, id)', 'set_status(actor, id, status)', 'toggle_item(actor, item_id, done)']),
     cls('TaskService', ['create(actor, data)', 'list_for(user)', 'update(actor, id, data)']),
     cls('NotificationService', ['notify(user_id, kind, text)', 'list_for(user)', 'mark_read(user, id)']),
     cls('HistoryService', ['record(entity, id, field, old, new)', 'for_entity(entity, id)']),
     cls('EventHub', ['connect(user_id, ws)', 'disconnect(user_id, ws)', 'publish(user_ids, event)'], ['connections: dict']),
     cls('Outbox', ['add(user_ids, event)'], ['items: list']),
    ]
    edges = [('AuthService','UserService',0),('TaskService','ChatService',1),('TaskService','NotificationService',1),('TaskService','HistoryService',1),
             ('OrderService','HistoryService',1),('OrderService','NotificationService',1),('ChatService','Outbox',1),('NotificationService','Outbox',1),
             ('Outbox','EventHub',1),('OrderService','AccessPolicy',1),('TaskService','AccessPolicy',1),('ChatService','AccessPolicy',1),('UserService','AccessPolicy',1)]
    es = '\n'.join(f'{a} -> {b} [arrowhead=open, style=dashed];' for a,b,_ in edges if a!='AuthService')
    dot('classes_services', f'''digraph G {{
rankdir=TB; nodesep=0.3; ranksep=0.8; bgcolor="white";
node [shape=record, fontname="{F}", fontsize=13, penwidth=1.2];
edge [fontname="{F}", penwidth=1.0, color="#444444"];
{chr(10).join(nodes)}
{es}
}}''')

# ---------- состояния задачи ----------
def status():
    dot('status2', f'''digraph G {{
rankdir=LR; nodesep=0.5; ranksep=0.7; bgcolor="white";
node [shape=box, style="rounded", fontname="{F}", fontsize=16, penwidth=1.3, margin="0.22,0.12"];
edge [fontname="{F}", fontsize=13, penwidth=1.2];
a [label="Новая"]; b [label="В работе"]; c [label="На проверке"]; d [label="Выполнена"];
a -> b [label="исполнитель\\nвзял в работу"]; b -> c [label="исполнитель, если\\nчек-лист заполнен"]; c -> d [label="административный\\nперсонал"];
c -> b [label="возврат на\\nдоработку", constraint=false]; d -> b [label="повторное\\nоткрытие", constraint=false];
}}''')

# ---------- связь переписки с задачей и заказом ----------
def linkage():
    dot('linkage', f'''digraph G {{
rankdir=LR; nodesep=0.4; ranksep=0.8; bgcolor="white";
node [shape=box, style="rounded", fontname="{F}", fontsize=16, penwidth=1.3, margin="0.22,0.12"];
edge [fontname="{F}", fontsize=13, penwidth=1.2];
o [label="Заказ\\n(получатель, срок,\\nпозиции, чек-лист)"]; t [label="Задача\\n(исполнитель, статус,\\nсрок)"]; c [label="Чат задачи\\n(order_id, task_id)"]; m [label="Сообщения"]; h [label="История\\nизменений"]; n [label="Уведомления"];
o -> t [label="1 : N"]; t -> c [label="1 : 1"]; c -> m [label="1 : N"]; o -> h [style=dashed]; t -> h [style=dashed]; t -> n [style=dashed]; o -> c [label="ссылка order_id", style=dotted];
}}''')

# ---------- диаграмма последовательности основного сценария ----------
def sequence():
    fig, ax = plt.subplots(figsize=(10.5, 7.4)); ax.set_xlim(0, 100); ax.set_ylim(0, 78); ax.axis('off')
    names = ['Сотрудник\n(админ. персонал)', 'Клиент\n(браузер)', 'Сервер\n(API, сервисы)', 'PostgreSQL', 'Исполнитель\n(упаковщик)']
    xs = [9, 29, 50, 71, 91]
    for x, n in zip(xs, names):
        ax.add_patch(FancyBboxPatch((x-9, 71), 18, 6.2, boxstyle='round,pad=0.2', fc='white', ec='black', lw=1.2))
        ax.text(x, 74.1, n, ha='center', va='center', fontsize=10.5)
        ax.plot([x, x], [2, 71], ls='--', color='gray', lw=0.9)
    st = [(0,1,66,'1. Заполняет карточку заказа'),(1,2,62,'2. POST /api/orders'),(2,3,58,'3. Заказ, позиции, чек-лист'),
          (0,1,54,'4. Создаёт задачу'),(1,2,50,'5. POST /api/tasks'),(2,3,46,'6. Задача, чат, уведомление'),
          (2,4,42,'7. WebSocket: сообщение и уведомление'),(4,2,38,'8. Сообщение в чате задачи'),
          (4,2,34,'9. Отмечает пункты чек-листа'),(2,3,30,'10. Пункты, история изменений'),
          (4,2,26,'11. Статус «На проверке»'),(2,2,22,None),(0,2,18,'12. Статус «Выполнена»'),
          (2,3,14,'13. Статусы задачи и заказа'),(2,0,10,'14. Уведомление постановщику')]
    for a, b, y, t in st:
        if t is None:
            ax.annotate('', xy=(xs[a]+0.6, y-2.6), xytext=(xs[a]+0.6, y), arrowprops=dict(arrowstyle='->', connectionstyle='arc3,rad=-1.4', lw=1.1))
            ax.text(xs[a]+4, y-1.3, 'проверка прав и чек-листа', fontsize=9.5, va='center'); continue
        ax.annotate('', xy=(xs[b], y), xytext=(xs[a], y), arrowprops=dict(arrowstyle='->', lw=1.2))
        ax.text((xs[a]+xs[b])/2, y+1.1, t, ha='center', fontsize=9.5)
    plt.savefig(IMG_DIR / 'seq2.png', dpi=200, bbox_inches='tight', facecolor='white'); plt.close()

for f in (er, arch, components, classes_domain, classes_services, status, linkage, sequence): f()
from PIL import Image
for n in ['er_chat','er_orders','er_aux','arch2','components','classes_domain','classes_services','status2','linkage','seq2']:
    print(n, Image.open(IMG_DIR / f'{n}.png').size)
