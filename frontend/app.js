"use strict";
/* CT-Flow: клиентская часть (чистый JavaScript, без сборки) */
const S = { token: localStorage.getItem("ct_token"), me: null, users: [], chats: [], chatId: null,
            messages: [], orders: [], tasks: [], notes: [], view: "chats", ws: null, retry: 0 };
const $ = (s, el = document) => el.querySelector(s);
const esc = (t) => String(t ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmt = (iso) => iso ? new Date(iso).toLocaleString("ru-RU", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" }) : "";
const fdate = (d) => d ? new Date(d + "T00:00:00").toLocaleDateString("ru-RU") : "—";
const ORDER_ST = { new: "Новый", packing: "Комплектация", ready: "Готов к отправке", shipped: "Отправлен" };
const TASK_ST = { new: "Новая", in_progress: "В работе", review: "На проверке", done: "Выполнена" };
const PRIO = { 1: "Низкий", 2: "Обычный", 3: "Срочный" };
const ROLES = { admin: "Администратор", manager: "Руководитель", staff: "Административный персонал", packer: "Упаковщик" };

async function api(path, opts = {}) {
  const res = await fetch("/api" + path, { method: opts.method || "GET",
    headers: { "Content-Type": "application/json", ...(S.token ? { Authorization: "Bearer " + S.token } : {}) },
    body: opts.body ? JSON.stringify(opts.body) : undefined });
  if (res.status === 401 && S.token) { logout(); throw new Error("Требуется вход"); }
  const data = res.status === 204 ? null : await res.json().catch(() => null);
  if (!res.ok) throw new Error(typeof data?.detail === "string" ? data.detail : "Ошибка запроса (" + res.status + ")");
  return data;
}
const can = { createOrder: () => ["admin", "manager", "staff"].includes(S.me.role),
              createTask: () => ["admin", "manager", "staff"].includes(S.me.role) };

/* ---------------- вход и выход ---------------- */
$("#login-form").addEventListener("submit", async (e) => {
  e.preventDefault(); const f = e.target;
  try {
    const r = await api("/auth/login", { method: "POST", body: { email: f.email.value, password: f.password.value } });
    S.token = r.access_token; localStorage.setItem("ct_token", S.token); await start();
  } catch (err) { $("#login-error").textContent = err.message; }
});
function logout() { localStorage.removeItem("ct_token"); S.token = null; S.ws && S.ws.close(); location.reload(); }
$("#logout").onclick = logout;

async function start() {
  try { S.me = await api("/me"); } catch { $("#login").classList.remove("hidden"); return; }
  $("#login").classList.add("hidden"); $("#app").classList.remove("hidden");
  $("#me-name").textContent = S.me.full_name; $("#me-role").textContent = ROLES[S.me.role];
  $("#nav-admin").classList.toggle("hidden", S.me.role !== "admin");
  S.users = await api("/users"); await loadNotes(); connectWS(); show(S.view);
}

/* ---------------- WebSocket ---------------- */
function connectWS() {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const ws = new WebSocket(`${proto}://${location.host}/ws?token=${encodeURIComponent(S.token)}`);
  S.ws = ws;
  ws.onopen = () => { S.retry = 0; ws._t = setInterval(() => ws.readyState === 1 && ws.send('{"type":"ping"}'), 25000); };
  ws.onmessage = (e) => onEvent(JSON.parse(e.data));
  ws.onclose = () => { clearInterval(ws._t); if (S.token) setTimeout(connectWS, Math.min(1000 * 2 ** S.retry++, 15000)); };
}
async function onEvent(ev) {
  if (ev.type === "message.new") {
    if (ev.chat_id === S.chatId) { S.messages.push(ev.message); drawMessages(); }
    if (S.view === "chats") { S.chats = await api("/chats"); drawChatList(); }
  } else if (ev.type === "notification.new") { S.notes.unshift(ev.notification); updateBadge(); if (S.view === "notifications") drawNotes(); }
  else if (ev.type === "task.updated" && S.view === "tasks") loadTasks();
  else if (ev.type === "task.updated" && S.view === "orders") loadOrders();
  else if (ev.type === "checklist.updated" && S.openOrder) openOrder(S.openOrder, true);
}

/* ---------------- навигация ---------------- */
$("#nav").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) show(b.dataset.view); });
function show(view) {
  S.view = view;
  document.querySelectorAll("#nav button").forEach(b => b.classList.toggle("active", b.dataset.view === view));
  ({ chats: viewChats, orders: viewOrders, tasks: viewTasks, notifications: viewNotes, admin: viewAdmin })[view]();
}
function updateBadge() { const n = S.notes.filter(x => !x.is_read).length; const b = $("#badge"); b.textContent = n; b.classList.toggle("hidden", !n); }
async function loadNotes() { S.notes = await api("/notifications"); updateBadge(); }

/* ---------------- чаты ---------------- */
async function viewChats() {
  $("#main").innerHTML = `<h2>Чаты</h2><div class="toolbar"><button class="secondary" id="new-chat">Новый чат</button></div>
    <div class="chat-layout"><div class="chat-list" id="chat-list"></div>
    <div class="chat-pane"><div class="chat-head" id="chat-head">Выберите чат</div><div class="msgs" id="msgs"></div>
    <form class="composer" id="composer"><input id="msg-input" placeholder="Сообщение" autocomplete="off"><button class="primary">Отправить</button></form></div></div>`;
  $("#new-chat").onclick = newChatDialog;
  $("#composer").onsubmit = (e) => { e.preventDefault(); const i = $("#msg-input"); if (!i.value.trim() || !S.chatId) return;
    S.ws.send(JSON.stringify({ type: "message.send", chat_id: Number(S.chatId), body: i.value })); i.value = ""; };
  S.chats = await api("/chats"); drawChatList(); if (S.chatId) openChat(S.chatId);
}
function drawChatList() {
  const el = $("#chat-list"); if (!el) return;
  el.innerHTML = S.chats.map(c => `<div class="chat-item ${c.id === S.chatId ? "active" : ""}" data-id="${c.id}">
    <div class="t">${esc(c.title || "Чат")}</div><div class="m">${esc(c.last_message || "Нет сообщений")}</div></div>`).join("") || '<div class="muted">Чатов пока нет</div>';
  el.querySelectorAll(".chat-item").forEach(i => i.onclick = () => openChat(+i.dataset.id));
}
async function openChat(id) {
  S.chatId = id; drawChatList(); const c = S.chats.find(x => x.id === id);
  let extra = "";
  if (c?.task_id) extra = `<button class="link" id="go-task">задача №${c.task_id}</button>`;
  if (c?.order_id) extra += ` <button class="link" id="go-order">заказ №${c.order_id}</button>`;
  $("#chat-head").innerHTML = `<span>${esc(c?.title || "Чат")}</span>${extra}`;
  if ($("#go-task")) $("#go-task").onclick = () => openTask(c.task_id);
  if ($("#go-order")) $("#go-order").onclick = () => openOrder(c.order_id);
  S.messages = await api(`/chats/${id}/messages`); drawMessages();
}
function drawMessages() {
  const el = $("#msgs"); if (!el) return;
  el.innerHTML = S.messages.map(m => m.is_system ? `<div class="msg system">${esc(m.body)} · ${fmt(m.created_at)}</div>` :
    `<div class="msg ${m.sender_id === S.me.id ? "mine" : ""}"><div class="who">${esc(m.sender_name)} · ${fmt(m.created_at)}</div>${esc(m.body)}</div>`).join("");
  el.scrollTop = el.scrollHeight;
}
function modal(html) {
  const bg = document.createElement("div"); bg.className = "modal-bg";
  bg.innerHTML = `<div class="card modal">${html}</div>`; document.body.appendChild(bg);
  bg.addEventListener("mousedown", (e) => { if (e.target === bg) bg.remove(); }); return bg;
}
function newChatDialog() {
  const others = S.users.filter(u => u.id !== S.me.id);
  const m = modal(`<h3>Новый чат</h3><form id="f"><label>Тип<select name="kind"><option value="direct">Личный</option><option value="group">Групповой</option></select></label>
    <label>Название (для группового)<input name="title"></label>
    <label>Участники<select name="members" multiple size="7">${others.map(u => `<option value="${u.id}">${esc(u.full_name)}</option>`).join("")}</select></label>
    <div class="error" id="err"></div><button class="primary">Создать</button></form>`);
  $("#f", m).onsubmit = async (e) => { e.preventDefault(); const f = e.target;
    try { const c = await api("/chats", { method: "POST", body: { kind: f.kind.value, title: f.title.value || null,
            member_ids: [...f.members.selectedOptions].map(o => +o.value) } });
      m.remove(); S.chats = await api("/chats"); S.chatId = c.id; viewChats(); } catch (err) { $("#err", m).textContent = err.message; } };
}

/* ---------------- заказы ---------------- */
async function viewOrders() {
  $("#main").innerHTML = `<h2>Заказы</h2><div class="toolbar">${can.createOrder() ? '<button class="primary" id="new-order">Новый заказ</button>' : ""}</div><div id="orders"></div>`;
  if (can.createOrder()) $("#new-order").onclick = newOrderDialog;
  loadOrders();
}
async function loadOrders() {
  S.orders = await api("/orders"); const el = $("#orders"); if (!el) return;
  el.innerHTML = `<table><tr><th>Номер</th><th>Получатель</th><th>Срок отправки</th><th>Позиций</th><th>Чек-лист</th><th>Статус</th></tr>` +
    S.orders.map(o => { const done = o.checklist.items.filter(i => i.is_done).length;
      return `<tr class="click" data-id="${o.id}"><td>${esc(o.number)}</td><td>${esc(o.recipient)}</td><td>${fdate(o.ship_by)}</td>
      <td>${o.items.length}</td><td>${done} / ${o.checklist.items.length}</td><td><span class="tag ${o.status}">${esc(o.status_name)}</span></td></tr>`; }).join("") + "</table>";
  el.querySelectorAll("tr.click").forEach(r => r.onclick = () => openOrder(+r.dataset.id));
}
function newOrderDialog() {
  const m = modal(`<h3>Новая карточка заказа</h3><form id="f">
    <div class="form-row"><label>Получатель<input name="recipient" required></label><label>Срок отправки<input name="ship_by" type="date" required></label></div>
    <label>Адрес доставки<input name="address"></label><h3>Позиции заказа</h3><div id="rows"></div>
    <button type="button" class="secondary" id="add-row">+ позиция</button><div class="error" id="err"></div><br><button class="primary">Создать заказ</button></form>`);
  const add = () => { const d = document.createElement("div"); d.className = "items-row";
    d.innerHTML = '<input placeholder="Наименование продукции" required><input type="number" min="1" placeholder="Кол-во" required>'; $("#rows", m).appendChild(d); };
  add(); $("#add-row", m).onclick = add;
  $("#f", m).onsubmit = async (e) => { e.preventDefault(); const f = e.target;
    const items = [...m.querySelectorAll(".items-row")].map(r => ({ product_name: r.children[0].value, quantity: +r.children[1].value }));
    try { const o = await api("/orders", { method: "POST", body: { recipient: f.recipient.value, delivery_address: f.address.value || null, ship_by: f.ship_by.value, items } });
      m.remove(); await loadOrders(); openOrder(o.id); } catch (err) { $("#err", m).textContent = err.message; } };
}
async function openOrder(id, refresh = false) {
  S.openOrder = id; let o;
  try { o = await api("/orders/" + id); } catch (err) { alert(err.message); return; }
  document.querySelectorAll(".modal-bg.order").forEach(x => x.remove());
  const tasks = o.tasks.map(t => `<div class="notice"><b>${esc(t.title)}</b><br><span class="muted">Исполнитель: ${esc(t.assignee_name || "не назначен")} ·
    <span class="tag ${t.status}">${esc(t.status_name)}</span></span><br><button class="link" data-task="${t.id}">карточка задачи</button> ·
    <button class="link" data-chat="${t.chat_id}">открыть чат</button></div>`).join("") || '<div class="muted">Задач по заказу пока нет</div>';
  const canStatus = ["admin", "manager", "staff"].includes(S.me.role);
  const m = modal(`<h3>Заказ ${esc(o.number)} <span class="tag ${o.status}">${esc(o.status_name)}</span></h3>
    <div class="muted">Получатель: <b style="color:#1f2430">${esc(o.recipient)}</b> · Адрес: ${esc(o.delivery_address || "—")} · Срок отправки: ${fdate(o.ship_by)}</div>
    <h3>Позиции</h3><table><tr><th>Наименование</th><th>Количество</th></tr>${o.items.map(i => `<tr><td>${esc(i.product_name)}</td><td>${i.quantity}</td></tr>`).join("")}</table>
    <h3>${esc(o.checklist.title)}</h3><div>${o.checklist.items.map(i => `<label class="checkrow ${i.is_done ? "done" : ""}"><input type="checkbox" data-item="${i.id}" ${i.is_done ? "checked" : ""} ${["ready", "shipped"].includes(o.status) ? "disabled" : ""}><span>${esc(i.label)}</span></label>`).join("")}</div>
    <h3>Связанные задачи и переписка</h3>${tasks}
    <h3>История изменений</h3>${o.history.map(h => `<div class="hist">${fmt(h.at)} · ${esc(h.by || "")}: ${esc(h.field)}${h.old ? ` — ${esc(h.old)} → ${esc(h.new)}` : ` — ${esc(h.new)}`}</div>`).join("")}
    <div class="toolbar" style="margin-top:12px">${canStatus && o.status === "ready" ? '<button class="primary" id="ship">Отметить как отправленный</button>' : ""}
    <div class="spacer"></div><button class="secondary" id="close">Закрыть</button></div><div class="error" id="err"></div>`);
  m.classList.add("order"); $("#close", m).onclick = () => { S.openOrder = null; m.remove(); };
  m.addEventListener("mousedown", (e) => { if (e.target === m) S.openOrder = null; });
  m.querySelectorAll("input[data-item]").forEach(cb => cb.onchange = async () => {
    try { await api("/checklist-items/" + cb.dataset.item, { method: "PATCH", body: { is_done: cb.checked } }); openOrder(id, true); }
    catch (err) { $("#err", m).textContent = err.message; cb.checked = !cb.checked; } });
  m.querySelectorAll("[data-task]").forEach(b => b.onclick = () => { m.remove(); openTask(+b.dataset.task); });
  m.querySelectorAll("[data-chat]").forEach(b => b.onclick = () => { m.remove(); S.chatId = +b.dataset.chat; show("chats"); });
  if ($("#ship", m)) $("#ship", m).onclick = async () => { try { await api(`/orders/${id}/status`, { method: "PATCH", body: { status: "shipped" } }); openOrder(id, true); loadOrders(); } catch (err) { $("#err", m).textContent = err.message; } };
}

/* ---------------- задачи ---------------- */
async function viewTasks() {
  $("#main").innerHTML = `<h2>Задачи</h2><div class="toolbar">${can.createTask() ? '<button class="primary" id="new-task">Новая задача</button>' : ""}</div><div class="board" id="board"></div>`;
  if (can.createTask()) $("#new-task").onclick = newTaskDialog;
  loadTasks();
}
async function loadTasks() {
  S.tasks = await api("/tasks"); const el = $("#board"); if (!el) return;
  el.innerHTML = Object.entries(TASK_ST).map(([k, name]) => `<div class="col"><h4>${name} (${S.tasks.filter(t => t.status === k).length})</h4>` +
    S.tasks.filter(t => t.status === k).map(t => `<div class="tcard prio${t.priority}" data-id="${t.id}"><div class="t">${esc(t.title)}</div>
      <div class="m">${esc(t.assignee_name || "не назначен")}${t.due_date ? " · до " + fdate(t.due_date) : ""}${t.order_number ? " · " + esc(t.order_number) : ""}</div></div>`).join("") + "</div>").join("");
  el.querySelectorAll(".tcard").forEach(c => c.onclick = () => openTask(+c.dataset.id));
}
async function newTaskDialog() {
  const orders = await api("/orders");
  const m = modal(`<h3>Новая задача</h3><form id="f"><label>Название<input name="title" required></label>
    <label>Описание<textarea name="description" rows="3"></textarea></label>
    <div class="form-row"><label>Исполнитель<select name="assignee"><option value="">— не назначен —</option>${S.users.filter(u => u.is_active).map(u => `<option value="${u.id}">${esc(u.full_name)} (${ROLES[u.role]})</option>`).join("")}</select></label>
    <label>Заказ<select name="order"><option value="">— без заказа —</option>${orders.map(o => `<option value="${o.id}">${esc(o.number)} · ${esc(o.recipient)}</option>`).join("")}</select></label></div>
    <div class="form-row"><label>Срок<input type="date" name="due"></label><label>Приоритет<select name="prio"><option value="2">Обычный</option><option value="3">Срочный</option><option value="1">Низкий</option></select></label></div>
    <div class="error" id="err"></div><button class="primary">Создать задачу</button></form>`);
  $("#f", m).onsubmit = async (e) => { e.preventDefault(); const f = e.target;
    try { await api("/tasks", { method: "POST", body: { title: f.title.value, description: f.description.value || null, priority: +f.prio.value,
        assignee_id: f.assignee.value ? +f.assignee.value : null, order_id: f.order.value ? +f.order.value : null, due_date: f.due.value || null } });
      m.remove(); loadTasks(); } catch (err) { $("#err", m).textContent = err.message; } };
}
const NEXT = { new: ["in_progress"], in_progress: ["review"], review: ["done", "in_progress"], done: ["in_progress"] };
async function openTask(id) {
  const [t, hist] = await Promise.all([api("/tasks").then(l => l.find(x => x.id === id)), api(`/tasks/${id}/history`)]);
  if (!t) return;
  const m = modal(`<h3>${esc(t.title)} <span class="tag ${t.status}">${esc(t.status_name)}</span></h3>
    <div class="muted">Исполнитель: ${esc(t.assignee_name || "не назначен")} · Поставил: ${esc(t.created_by_name)} · Срок: ${fdate(t.due_date)} · Приоритет: ${PRIO[t.priority]}${t.order_number ? " · Заказ: " + esc(t.order_number) : ""}</div>
    <p>${esc(t.description || "Описание не указано")}</p>
    <div class="toolbar">${NEXT[t.status].map(s => `<button class="secondary" data-s="${s}">→ ${TASK_ST[s]}</button>`).join("")}
    ${t.chat_id ? '<button class="secondary" id="chat">Открыть чат</button>' : ""}${t.order_id ? '<button class="secondary" id="ord">Карточка заказа</button>' : ""}
    <div class="spacer"></div><button class="secondary" id="close">Закрыть</button></div><div class="error" id="err"></div>
    <h3>История изменений</h3>${hist.map(h => `<div class="hist">${fmt(h.at)} · ${esc(h.by || "")}: ${esc(h.field)} — ${esc(h.old || "")}${h.old ? " → " : ""}${esc(h.new || "")}</div>`).join("")}`);
  $("#close", m).onclick = () => m.remove();
  m.querySelectorAll("[data-s]").forEach(b => b.onclick = async () => {
    try { await api("/tasks/" + id, { method: "PATCH", body: { status: b.dataset.s } }); m.remove(); loadTasks(); openTask(id); }
    catch (err) { $("#err", m).textContent = err.message; } });
  if ($("#chat", m)) $("#chat", m).onclick = () => { m.remove(); S.chatId = t.chat_id; show("chats"); };
  if ($("#ord", m)) $("#ord", m).onclick = () => { m.remove(); openOrder(t.order_id); };
}

/* ---------------- уведомления ---------------- */
async function viewNotes() { $("#main").innerHTML = '<h2>Уведомления</h2><div id="notes"></div>'; await loadNotes(); drawNotes(); }
function drawNotes() {
  const el = $("#notes"); if (!el) return;
  el.innerHTML = S.notes.map(n => `<div class="notice ${n.is_read ? "" : "unread"}" data-id="${n.id}">${esc(n.text)}<br><span class="muted">${fmt(n.created_at)}</span>
    ${n.is_read ? "" : ' <button class="link" data-read="1">отметить прочитанным</button>'}</div>`).join("") || '<div class="muted">Уведомлений нет</div>';
  el.querySelectorAll("[data-read]").forEach(b => b.onclick = async (e) => { const id = +e.target.closest(".notice").dataset.id;
    await api(`/notifications/${id}/read`, { method: "POST" }); S.notes.find(x => x.id === id).is_read = true; updateBadge(); drawNotes(); });
}

/* ---------------- администрирование ---------------- */
async function viewAdmin() {
  S.users = await api("/users");
  $("#main").innerHTML = `<h2>Пользователи</h2><div class="grid2"><div><table><tr><th>ФИО</th><th>Роль</th><th>Договор</th></tr>
    ${S.users.map(u => `<tr><td>${esc(u.full_name)}<br><span class="muted">${esc(u.email)}</span></td><td>${ROLES[u.role]}</td><td>${u.contract_type === "civil" ? "ГПХ" : "Трудовой"}</td></tr>`).join("")}</table></div>
    <form class="card" id="f"><h3 style="margin-top:0">Новая учётная запись</h3><label>ФИО<input name="name" required></label><label>Электронная почта<input name="email" type="email" required></label>
    <label>Пароль<input name="password" type="password" minlength="6" required></label>
    <div class="form-row"><label>Роль<select name="role">${Object.entries(ROLES).map(([k, v]) => `<option value="${k}">${v}</option>`).join("")}</select></label>
    <label>Договор<select name="contract"><option value="employment">Трудовой</option><option value="civil">ГПХ</option></select></label></div>
    <div class="error" id="err"></div><button class="primary">Создать</button></form></div>`;
  $("#f").onsubmit = async (e) => { e.preventDefault(); const f = e.target;
    try { await api("/users", { method: "POST", body: { full_name: f.name.value, email: f.email.value, password: f.password.value, role: f.role.value, contract_type: f.contract.value } }); viewAdmin(); }
    catch (err) { $("#err").textContent = err.message; } };
}

if (S.token) start(); else $("#login").classList.remove("hidden");
