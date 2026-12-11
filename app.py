import os
from datetime import date, datetime
from functools import wraps

from dotenv import load_dotenv
from flask import (
    Flask,
    abort,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from psycopg2.extras import RealDictCursor
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import check_password_hash, generate_password_hash
import psycopg2

load_dotenv()

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-secret-change-in-production")
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_port=1)

DATABASE_URL = os.environ.get("DATABASE_URL")
if not DATABASE_URL:
    raise RuntimeError("DATABASE_URL environment variable is required")


# ---------- Database helpers ----------

def get_db():
    """Open a new PostgreSQL connection. Use inside a `with` block."""
    return psycopg2.connect(DATABASE_URL)


def init_db():
    """Create all tables and indexes once at startup (idempotent)."""
    with get_db() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    id SERIAL PRIMARY KEY,
                    username VARCHAR(80) UNIQUE NOT NULL,
                    email VARCHAR(255) UNIQUE NOT NULL,
                    password_hash VARCHAR(255) NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
            """)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS categories (
                    id SERIAL PRIMARY KEY,
                    name VARCHAR(100) NOT NULL,
                    color VARCHAR(20) DEFAULT '#6366f1',
                    user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
            """)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS expenses (
                    id SERIAL PRIMARY KEY,
                    date DATE NOT NULL,
                    merchant VARCHAR(255) NOT NULL,
                    amount NUMERIC(12, 2) NOT NULL CHECK (amount > 0),
                    category_id INTEGER REFERENCES categories(id) ON DELETE SET NULL,
                    payment_method VARCHAR(100),
                    notes TEXT,
                    user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
            """)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS app_settings (
                    user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
                    key VARCHAR(100) NOT NULL,
                    value TEXT NOT NULL,
                    PRIMARY KEY (user_id, key)
                );
            """)
            cur.execute("CREATE INDEX IF NOT EXISTS idx_expenses_user_date ON expenses(user_id, date DESC);")
            cur.execute("CREATE INDEX IF NOT EXISTS idx_expenses_category ON expenses(category_id);")
            conn.commit()


def seed_defaults():
    """Create a demo user and default categories if the database is empty."""
    with get_db() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM users LIMIT 1")
            row = cur.fetchone()
            if row:
                user_id = row[0]
            else:
                cur.execute(
                    "INSERT INTO users (username, email, password_hash) VALUES (%s, %s, %s) RETURNING id",
                    ("demo", "demo@example.com", generate_password_hash("password123")),
                )
                user_id = cur.fetchone()[0]

            cur.execute("SELECT id FROM categories WHERE user_id = %s LIMIT 1", (user_id,))
            if not cur.fetchone():
                default_categories = [
                    ("Food & Dining", "#ef4444"),
                    ("Transport", "#3b82f6"),
                    ("Utilities", "#10b981"),
                    ("Entertainment", "#a855f7"),
                    ("Shopping", "#f59e0b"),
                    ("Health", "#ec4899"),
                    ("Other", "#6b7280"),
                ]
                for name, color in default_categories:
                    cur.execute(
                        "INSERT INTO categories (name, color, user_id) VALUES (%s, %s, %s)",
                        (name, color, user_id),
                    )
            conn.commit()


# ---------- Auth & settings helpers ----------

def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)

    return wrapped


def current_user_id():
    return session.get("user_id")


def get_settings(user_id):
    with get_db() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT key, value FROM app_settings WHERE user_id = %s", (user_id,))
            rows = cur.fetchall()
    settings = {row["key"]: row["value"] for row in rows}
    settings.setdefault("monthly_budget", "0")
    settings.setdefault("currency", "USD")
    settings.setdefault("site_name", "Expense Tracker")
    return settings


def set_setting(user_id, key, value):
    with get_db() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO app_settings (user_id, key, value)
                VALUES (%s, %s, %s)
                ON CONFLICT (user_id, key) DO UPDATE SET value = EXCLUDED.value
                """,
                (user_id, key, value),
            )
            conn.commit()


def parse_expense_form(form):
    """Validate expense form data. Returns (data, errors)."""
    errors = []
    date_val = form.get("date", "").strip()
    merchant = form.get("merchant", "").strip()
    amount = form.get("amount", "").strip()
    category_id = form.get("category_id") or None
    payment_method = form.get("payment_method", "").strip() or None
    notes = form.get("notes", "").strip() or None

    if not date_val:
        errors.append("Date is required.")
    else:
        try:
            if datetime.strptime(date_val, "%Y-%m-%d").date() > date.today():
                errors.append("Date cannot be in the future.")
        except ValueError:
            errors.append("Invalid date format.")

    if not merchant:
        errors.append("Merchant or description is required.")

    amount_val = None
    try:
        amount_val = float(amount)
        if amount_val <= 0:
            errors.append("Amount must be a positive number.")
    except (ValueError, TypeError):
        errors.append("Amount must be a valid number.")

    data = {
        "date": date_val,
        "merchant": merchant,
        "amount": amount_val,
        "category_id": category_id,
        "payment_method": payment_method,
        "notes": notes,
    }
    return data, errors


# ---------- Routes ----------

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        with get_db() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute("SELECT * FROM users WHERE username = %s", (username,))
                user = cur.fetchone()
        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session["user_id"] = user["id"]
            session["username"] = user["username"]
            flash("Welcome back!", "success")
            return redirect(request.args.get("next") or url_for("dashboard"))
        flash("Invalid username or password", "error")
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    flash("You have been signed out.", "info")
    return redirect(url_for("login"))


@app.route("/")
@login_required
def dashboard():
    user_id = current_user_id()
    settings = get_settings(user_id)
    month = request.args.get("month", date.today().strftime("%Y-%m"))

    with get_db() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """
                SELECT COALESCE(SUM(amount), 0) AS total, COUNT(*) AS count
                FROM expenses
                WHERE user_id = %s AND to_char(date, 'YYYY-MM') = %s
                """,
                (user_id, month),
            )
            summary = cur.fetchone()

            cur.execute(
                """
                SELECT e.id, e.date, e.merchant, e.amount, e.payment_method, e.notes,
                       c.name AS category, c.color
                FROM expenses e
                LEFT JOIN categories c ON e.category_id = c.id
                WHERE e.user_id = %s AND to_char(e.date, 'YYYY-MM') = %s
                ORDER BY e.date DESC, e.id DESC
                LIMIT 10
                """,
                (user_id, month),
            )
            recent = cur.fetchall()

    budget = float(settings.get("monthly_budget") or 0)
    total = float(summary["total"] or 0)
    remaining = budget - total if budget > 0 else None
    over_budget = budget > 0 and total > budget

    return render_template(
        "dashboard.html",
        month=month,
        summary=summary,
        recent=recent,
        budget=budget,
        remaining=remaining,
        over_budget=over_budget,
        settings=settings,
    )


# Whitelist mapping keeps ORDER BY safe: user input never reaches the SQL text directly.
SORT_COLUMNS = {
    "date": "e.date",
    "merchant": "e.merchant",
    "amount": "e.amount",
    "category": "c.name",
    "payment_method": "e.payment_method",
}


@app.route("/expenses")
@login_required
def expenses_list():
    user_id = current_user_id()
    settings = get_settings(user_id)
    month = request.args.get("month", date.today().strftime("%Y-%m"))
    try:
        page = max(1, int(request.args.get("page", 1)))
    except ValueError:
        page = 1
    per_page = 10
    offset = (page - 1) * per_page
    sort = request.args.get("sort", "date")
    if sort not in SORT_COLUMNS:
        sort = "date"
    direction = "ASC" if request.args.get("direction") == "asc" else "DESC"

    with get_db() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """
                SELECT COUNT(*) AS total
                FROM expenses e
                WHERE e.user_id = %s AND to_char(e.date, 'YYYY-MM') = %s
                """,
                (user_id, month),
            )
            total_count = cur.fetchone()["total"]

            query = f"""
                SELECT e.id, e.date, e.merchant, e.amount, e.payment_method, e.notes,
                       c.name AS category, c.color
                FROM expenses e
                LEFT JOIN categories c ON e.category_id = c.id
                WHERE e.user_id = %s AND to_char(e.date, 'YYYY-MM') = %s
                ORDER BY {SORT_COLUMNS[sort]} {direction}, e.id DESC
                LIMIT %s OFFSET %s
            """
            cur.execute(query, (user_id, month, per_page, offset))
            expenses = cur.fetchall()

    total_pages = (total_count + per_page - 1) // per_page if total_count else 1

    return render_template(
        "expenses.html",
        expenses=expenses,
        month=month,
        page=page,
        total_pages=total_pages,
        total_count=total_count,
        sort=sort,
        direction=direction.lower(),
        settings=settings,
    )


@app.route("/expenses/add", methods=["GET", "POST"])
@login_required
def add_expense():
    user_id = current_user_id()
    settings = get_settings(user_id)

    with get_db() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT id, name, color FROM categories WHERE user_id = %s ORDER BY name", (user_id,))
            categories = cur.fetchall()

    if request.method == "POST":
        data, errors = parse_expense_form(request.form)
        if errors:
            for error in errors:
                flash(error, "error")
            return render_template("expense_form.html", categories=categories, settings=settings, form=request.form)

        with get_db() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO expenses (date, merchant, amount, category_id, payment_method, notes, user_id)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    """,
                    (data["date"], data["merchant"], data["amount"], data["category_id"],
                     data["payment_method"], data["notes"], user_id),
                )
                conn.commit()
        flash("Expense added successfully.", "success")
        return redirect(url_for("expenses_list", month=data["date"][:7]))

    return render_template("expense_form.html", categories=categories, settings=settings, form={})


@app.route("/expenses/<int:expense_id>/edit", methods=["GET", "POST"])
@login_required
def edit_expense(expense_id):
    user_id = current_user_id()
    settings = get_settings(user_id)

    with get_db() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT * FROM expenses WHERE id = %s AND user_id = %s", (expense_id, user_id))
            expense = cur.fetchone()
            if not expense:
                abort(404)
            cur.execute("SELECT id, name, color FROM categories WHERE user_id = %s ORDER BY name", (user_id,))
            categories = cur.fetchall()

    if request.method == "POST":
        data, errors = parse_expense_form(request.form)
        if errors:
            for error in errors:
                flash(error, "error")
            return render_template(
                "expense_form.html", expense=expense, categories=categories,
                settings=settings, form=request.form,
            )

        with get_db() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE expenses
                    SET date = %s, merchant = %s, amount = %s, category_id = %s,
                        payment_method = %s, notes = %s, updated_at = CURRENT_TIMESTAMP
                    WHERE id = %s AND user_id = %s
                    """,
                    (data["date"], data["merchant"], data["amount"], data["category_id"],
                     data["payment_method"], data["notes"], expense_id, user_id),
                )
                conn.commit()
        flash("Expense updated successfully.", "success")
        return redirect(url_for("expenses_list", month=data["date"][:7]))

    return render_template(
        "expense_form.html", expense=expense, categories=categories, settings=settings, form=expense,
    )


@app.route("/expenses/<int:expense_id>/delete", methods=["POST"])
@login_required
def delete_expense(expense_id):
    user_id = current_user_id()
    with get_db() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM expenses WHERE id = %s AND user_id = %s", (expense_id, user_id))
            conn.commit()
    flash("Expense deleted.", "success")
    return redirect(request.referrer or url_for("expenses_list"))


@app.route("/categories", methods=["GET", "POST"])
@login_required
def categories_list():
    user_id = current_user_id()
    settings = get_settings(user_id)

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        color = request.form.get("color", "#6366f1")
        if not name:
            flash("Category name is required.", "error")
        else:
            with get_db() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "INSERT INTO categories (name, color, user_id) VALUES (%s, %s, %s)",
                        (name, color, user_id),
                    )
                    conn.commit()
            flash("Category added.", "success")
        return redirect(url_for("categories_list"))

    with get_db() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """
                SELECT c.id, c.name, c.color, COUNT(e.id) AS expense_count
                FROM categories c
                LEFT JOIN expenses e ON e.category_id = c.id AND e.user_id = c.user_id
                WHERE c.user_id = %s
                GROUP BY c.id, c.name, c.color
                ORDER BY c.name
                """,
                (user_id,),
            )
            categories = cur.fetchall()

    return render_template("categories.html", categories=categories, settings=settings)


@app.route("/categories/<int:category_id>/edit", methods=["POST"])
@login_required
def edit_category(category_id):
    user_id = current_user_id()
    name = request.form.get("name", "").strip()
    color = request.form.get("color", "#6366f1")
    if not name:
        flash("Category name is required.", "error")
        return redirect(url_for("categories_list"))
    with get_db() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE categories SET name = %s, color = %s WHERE id = %s AND user_id = %s",
                (name, color, category_id, user_id),
            )
            conn.commit()
    flash("Category updated.", "success")
    return redirect(url_for("categories_list"))


@app.route("/categories/<int:category_id>/delete", methods=["POST"])
@login_required
def delete_category(category_id):
    user_id = current_user_id()
    with get_db() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT COUNT(*) FROM expenses WHERE category_id = %s AND user_id = %s",
                (category_id, user_id),
            )
            if cur.fetchone()[0] > 0:
                flash("Cannot delete a category that is in use by expenses.", "error")
            else:
                cur.execute("DELETE FROM categories WHERE id = %s AND user_id = %s", (category_id, user_id))
                conn.commit()
                flash("Category deleted.", "success")
    return redirect(url_for("categories_list"))


@app.route("/settings", methods=["GET", "POST"])
@login_required
def settings_page():
    user_id = current_user_id()
    settings = get_settings(user_id)

    if request.method == "POST":
        budget = request.form.get("monthly_budget", "0").strip()
        currency = request.form.get("currency", "USD").strip()
        site_name = request.form.get("site_name", "Expense Tracker").strip()
        try:
            float(budget)
        except ValueError:
            flash("Budget must be a valid number.", "error")
            return render_template("settings.html", settings=settings)

        set_setting(user_id, "monthly_budget", budget)
        set_setting(user_id, "currency", currency)
        set_setting(user_id, "site_name", site_name)
        flash("Settings saved.", "success")
        return redirect(url_for("settings_page"))

    return render_template("settings.html", settings=settings)


@app.route("/api/monthly-summary")
@login_required
def monthly_summary():
    user_id = current_user_id()
    with get_db() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """
                SELECT to_char(date, 'YYYY-MM') AS month,
                       COALESCE(SUM(amount), 0) AS total,
                       COUNT(*) AS count
                FROM expenses
                WHERE user_id = %s
                GROUP BY to_char(date, 'YYYY-MM')
                ORDER BY month DESC
                LIMIT 12
                """,
                (user_id,),
            )
            data = cur.fetchall()
    return jsonify(data)


@app.errorhandler(404)
def not_found(e):
    return render_template("404.html"), 404


@app.errorhandler(500)
def server_error(e):
    return render_template("500.html"), 500


if __name__ == "__main__":
    init_db()
    seed_defaults()
    app.run(debug=True, host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))