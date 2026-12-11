// Front-end demo of the Expense Tracker.
// Data lives in localStorage so it works on the static preview.
// The real data and routes are served by app.py (Flask + PostgreSQL).

const STORE_KEY = "expense_tracker_demo";

const defaultState = {
  settings: { monthly_budget: "1500", currency: "USD", site_name: "Expense Tracker" },
  categories: [
    { id: 1, name: "Food & Dining", color: "#ef4444" },
    { id: 2, name: "Transport", color: "#3b82f6" },
    { id: 3, name: "Utilities", color: "#10b981" },
    { id: 4, name: "Entertainment", color: "#a855f7" },
    { id: 5, name: "Shopping", color: "#f59e0b" },
    { id: 6, name: "Health", color: "#ec4899" },
    { id: 7, name: "Other", color: "#6b7280" },
  ],
  expenses: [
    { id: 1, date: "2025-01-03", merchant: "Starbucks", amount: 6.5, category_id: 1, payment_method: "Card", notes: "" },
    { id: 2, date: "2025-01-05", merchant: "Uber", amount: 18.2, category_id: 2, payment_method: "Card", notes: "" },
    { id: 3, date: "2025-01-09", merchant: "Electric Co.", amount: 84.0, category_id: 3, payment_method: "Bank", notes: "January bill" },
    { id: 4, date: "2025-01-14", merchant: "Netflix", amount: 15.49, category_id: 4, payment_method: "Card", notes: "" },
    { id: 5, date: "2025-01-18", merchant: "Whole Foods", amount: 112.35, category_id: 1, payment_method: "Card", notes: "" },
  ],
  nextId: 100,
  loggedIn: false,
};

function loadState() {
  const raw = localStorage.getItem(STORE_KEY);
  return raw ? JSON.parse(raw) : structuredClone(defaultState);
}

let state = loadState();

function saveState() {
  localStorage.setItem(STORE_KEY, JSON.stringify(state));
}

function money(n) {
  const cur = state.settings.currency || "USD";
  return new Intl.NumberFormat("en-US", { style: "currency", currency: cur }).format(n);
}

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function catById(id) {
  return state.categories.find((c) => c.id === Number(id));
}

function currentMonth() {
  return location.hash.includes("month=") ? location.hash.split("month=")[1] : new Date().toISOString().slice(0, 7);
}

// ---------- Auth ----------

document.getElementById("login-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const u = document.getElementById("login-username").value.trim();
  const p = document.getElementById("login-password").value;
  if (u === "demo" && p === "password123") {
    state.loggedIn = true;
    saveState();
    document.getElementById("login-error").classList.add("hidden");
    showApp();
  } else {
    document.getElementById("login-error").classList.remove("hidden");
  }
});

document.getElementById("logout-btn").addEventListener("click", () => {
  state.loggedIn = false;
  saveState();
  location.hash = "";
  showLogin();
});

function showLogin() {
  document.getElementById("login-view").classList.remove("hidden");
  document.getElementById("app-view").classList.add("hidden");
}

function showApp() {
  document.getElementById("login-view").classList.add("hidden");
  document.getElementById("app-view").classList.remove("hidden");
  render();
}

// ---------- Router ----------

window.addEventListener("hashchange", render);

function render() {
  if (!state.loggedIn) return showLogin();
  const route = (location.hash || "#dashboard").replace("#", "").split("?")[0];
  const page = document.getElementById("page");
  const views = { dashboard: viewDashboard, expenses: viewExpenses, categories: viewCategories, settings: viewSettings };
  (views[route] || viewDashboard)(page);
}

// ---------- Views ----------

function viewDashboard(el) {
  const month = currentMonth();
  const list = state.expenses.filter((x) => x.date.startsWith(month));
  const total = list.reduce((s, x) => s + Number(x.amount), 0);
  const budget = Number(state.settings.monthly_budget || 0);
  const remaining = budget > 0 ? budget - total : null;
  const over = budget > 0 && total > budget;
  const recent = [...list].sort((a, b) => b.date.localeCompare(a.date)).slice(0, 10);

  el.innerHTML = `
    <div class="flex items-center justify-between">
      <h2 class="text-xl font-bold">Dashboard</h2>
      <input type="month" value="${month}" onchange="location.hash='#dashboard?month='+this.value" class="border rounded px-2 py-1">
    </div>
    <div class="grid sm:grid-cols-3 gap-4">
      <div class="bg-white rounded-xl shadow p-5"><p class="text-sm text-slate-500">Spent this month</p><p class="text-2xl font-bold">${money(total)}</p></div>
      <div class="bg-white rounded-xl shadow p-5"><p class="text-sm text-slate-500">Budget</p><p class="text-2xl font-bold">${budget ? money(budget) : "Not set"}</p></div>
      <div class="bg-white rounded-xl shadow p-5"><p class="text-sm text-slate-500">Remaining</p><p class="text-2xl font-bold ${over ? "text-red-600" : "text-emerald-600"}">${remaining === null ? "-" : money(remaining)}</p></div>
    </div>
    ${over ? `<div class="bg-red-50 border border-red-200 text-red-700 rounded p-3">You are over budget this month.</div>` : ""}
    <div class="bg-white rounded-xl shadow p-5">
      <div class="flex justify-between mb-3"><h3 class="font-semibold">Recent expenses</h3><a href="#expenses" class="text-indigo-600 text-sm">View all</a></div>
      ${expenseTable(recent, false)}
    </div>`;
}

function expenseTable(rows, withActions = true) {
  if (!rows.length) return `<p class="text-slate-500 text-sm">No expenses yet.</p>`;
  return `
    <div class="overflow-x-auto">
    <table class="w-full text-sm">
      <thead class="text-left text-slate-500 border-b">
        <tr><th class="py-2">Date</th><th>Merchant</th><th>Category</th><th>Payment</th><th class="text-right">Amount</th>${withActions ? '<th class="text-right">Actions</th>' : ""}</tr>
      </thead>
      <tbody>
        ${rows.map((x) => {
          const c = catById(x.category_id);
          return `<tr class="border-b last:border-0">
            <td class="py-2">${esc(x.date)}</td>
            <td>${esc(x.merchant)}</td>
            <td>${c ? `<span class="inline-block w-2 h-2 rounded-full mr-1" style="background:${c.color}"></span>${esc(c.name)}` : "-"}</td>
            <td>${esc(x.payment_method || "-")}</td>
            <td class="text-right font-medium">${money(x.amount)}</td>
            ${withActions ? `<td class="text-right space-x-2">
              <button class="text-indigo-600" onclick="editExpense(${x.id})">Edit</button>
              <button class="text-red-600" onclick="deleteExpense(${x.id})">Delete</button>
            </td>` : ""}
          </tr>`;
        }).join("")}
      </tbody>
    </table>
    </div>`;
}

function viewExpenses(el, editId = null) {
  const month = currentMonth();
  const rows = state.expenses.filter((x) => x.date.startsWith(month)).sort((a, b) => b.date.localeCompare(a.date));
  const editing = editId ? state.expenses.find((x) => x.id === editId) : null;

  el.innerHTML = `
    <div class="flex items-center justify-between flex-wrap gap-2">
      <h2 class="text-xl font-bold">Expenses</h2>
      <input type="month" value="${month}" onchange="location.hash='#expenses?month='+this.value" class="border rounded px-2 py-1">
    </div>
    <form id="expense-form" class="bg-white rounded-xl shadow p-5 grid sm:grid-cols-2 gap-3">
      <h3 class="sm:col-span-2 font-semibold">${editing ? "Edit expense" : "Add expense"}</h3>
      <input name="date" type="date" required max="${new Date().toISOString().slice(0, 10)}" value="${editing ? editing.date : new Date().toISOString().slice(0, 10)}" class="border rounded px-3 py-2">
      <input name="merchant" required placeholder="Merchant / description" value="${esc(editing?.merchant || "")}" class="border rounded px-3 py-2">
      <input name="amount" type="number" step="0.01" min="0.01" required placeholder="Amount" value="${editing?.amount ?? ""}" class="border rounded px-3 py-2">
      <select name="category_id" class="border rounded px-3 py-2">
        <option value="">No category</option>
        ${state.categories.map((c) => `<option value="${c.id}" ${editing?.category_id === c.id ? "selected" : ""}>${esc(c.name)}</option>`).join("")}
      </select>
      <input name="payment_method" placeholder="Payment method" value="${esc(editing?.payment_method || "")}" class="border rounded px-3 py-2">
      <input name="notes" placeholder="Notes" value="${esc(editing?.notes || "")}" class="border rounded px-3 py-2">
      <div class="sm:col-span-2 flex gap-2">
        <button class="bg-indigo-600 hover:bg-indigo-700 text-white rounded px-4 py-2">${editing ? "Save changes" : "Add expense"}</button>
        ${editing ? `<a href="#expenses" class="px-4 py-2 border rounded">Cancel</a>` : ""}
      </div>
      <p id="expense-error" class="sm:col-span-2 text-sm text-red-600 hidden"></p>
    </form>
    <div class="bg-white rounded-xl shadow p-5">${expenseTable(rows)}</div>`;

  document.getElementById("expense-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const f = Object.fromEntries(new FormData(e.target));
    const errBox = document.getElementById("expense-error");
    const amount = parseFloat(f.amount);
    if (!(amount > 0)) return showErr(errBox, "Amount must be a positive number.");
    if (f.date > new Date().toISOString().slice(0, 10)) return showErr(errBox, "Date cannot be in the future.");

    const data = {
      date: f.date,
      merchant: f.merchant.trim(),
      amount,
      category_id: f.category_id ? Number(f.category_id) : null,
      payment_method: f.payment_method.trim(),
      notes: f.notes.trim(),
    };
    if (editing) {
      Object.assign(editing, data);
    } else {
      state.expenses.push({ id: state.nextId++, ...data });
    }
    saveState();
    location.hash = "#expenses?month=" + data.date.slice(0, 7);
    render();
  });
}

function showErr(el, msg) {
  el.textContent = msg;
  el.classList.remove("hidden");
}

function editExpense(id) {
  viewExpenses(document.getElementById("page"), id);
  window.scrollTo({ top: 0, behavior: "smooth" });
}

function deleteExpense(id) {
  if (!confirm("Delete this expense?")) return;
  state.expenses = state.expenses.filter((x) => x.id !== id);
  saveState();
  render();
}

function viewCategories(el) {
  el.innerHTML = `
    <h2 class="text-xl font-bold">Categories</h2>
    <form id="cat-form" class="bg-white rounded-xl shadow p-5 flex flex-wrap gap-3 items-end">
      <div><label class="block text-sm text-slate-500">Name</label><input name="name" required class="border rounded px-3 py-2"></div>
      <div><label class="block text-sm text-slate-500">Color</label><input name="color" type="color" value="#6366f1" class="h-10 w-16 border rounded"></div>
      <button class="bg-indigo-600 hover:bg-indigo-700 text-white rounded px-4 py-2">Add category</button>
    </form>
    <div class="bg-white rounded-xl shadow p-5">
      <ul class="divide-y">
        ${state.categories.map((c) => {
          const count = state.expenses.filter((x) => x.category_id === c.id).length;
          return `<li class="py-2 flex items-center justify-between">
            <span><span class="inline-block w-3 h-3 rounded-full mr-2" style="background:${c.color}"></span>${esc(c.name)}</span>
            <span class="text-sm text-slate-500">${count} expenses
              <button class="text-red-600 ml-3" onclick="deleteCategory(${c.id})">Delete</button></span>
          </li>`;
        }).join("")}
      </ul>
    </div>`;

  document.getElementById("cat-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const f = Object.fromEntries(new FormData(e.target));
    state.categories.push({ id: state.nextId++, name: f.name.trim(), color: f.color });
    saveState();
    render();
  });
}

function deleteCategory(id) {
  if (state.expenses.some((x) => x.category_id === id)) {
    alert("Cannot delete a category that is in use by expenses.");
    return;
  }
  state.categories = state.categories.filter((c) => c.id !== id);
  saveState();
  render();
}

function viewSettings(el) {
  const s = state.settings;
  el.innerHTML = `
    <h2 class="text-xl font-bold">Settings</h2>
    <form id="settings-form" class="bg-white rounded-xl shadow p-5 grid sm:grid-cols-2 gap-3 max-w-xl">
      <div><label class="block text-sm text-slate-500">Monthly budget</label><input name="monthly_budget" type="number" step="0.01" value="${esc(s.monthly_budget)}" class="border rounded px-3 py-2 w-full"></div>
      <div><label class="block text-sm text-slate-500">Currency</label><input name="currency" value="${esc(s.currency)}" class="border rounded px-3 py-2 w-full"></div>
      <div class="sm:col-span-2"><label class="block text-sm text-slate-500">Site name</label><input name="site_name" value="${esc(s.site_name)}" class="border rounded px-3 py-2 w-full"></div>
      <div class="sm:col-span-2"><button class="bg-indigo-600 hover:bg-indigo-700 text-white rounded px-4 py-2">Save settings</button></div>
    </form>`;

  document.getElementById("settings-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const f = Object.fromEntries(new FormData(e.target));
    state.settings = {
      monthly_budget: String(parseFloat(f.monthly_budget) || 0),
      currency: f.currency.trim() || "USD",
      site_name: f.site_name.trim() || "Expense Tracker",
    };
    saveState();
    alert("Settings saved.");
    render();
  });
}

// Expose handlers used by inline onclick attributes
window.editExpense = editExpense;
window.deleteExpense = deleteExpense;
window.deleteCategory = deleteCategory;

// Start
if (state.loggedIn) showApp(); else showLogin();