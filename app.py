import calendar
import math
import sqlite3
from datetime import date, datetime
from functools import wraps

from flask import (Flask, flash, g, redirect, render_template, request,
                   session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

app = Flask(__name__)
app.secret_key = "change-this-to-any-secret-text"
DB = "payroll.db"
PER_PAGE = 6
PAY_DAY=25


# -————————————————————— database
def db():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    return con


def init_db():
    with db() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS users(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            emp_code TEXT UNIQUE,
            username TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'employee',
            full_name TEXT NOT NULL,
            department TEXT NOT NULL DEFAULT '',
            job_title TEXT NOT NULL DEFAULT '',
            base_salary REAL NOT NULL DEFAULT 0,
            deductions REAL NOT NULL DEFAULT 0,
            payment_method TEXT NOT NULL DEFAULT 'Bank transfer',
            account_last4 TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS bonus_pools(
            month TEXT PRIMARY KEY,
            pool REAL NOT NULL,
            applied_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS payments(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            month TEXT NOT NULL,
            base REAL NOT NULL,
            bonus REAL NOT NULL,
            deductions REAL NOT NULL,
            net REAL NOT NULL,
            UNIQUE(user_id, month)
        );
        """)
        if not con.execute("SELECT 1 FROM users WHERE role='admin'").fetchone():
            con.execute(
                "INSERT INTO users(username,password,role,full_name,job_title) VALUES(?,?,?,?,?)",
                ("admin", generate_password_hash("admin123"), "admin",
                 "Administrator", "Administrator"))


# -————————————————————— helpers
def cur_month():
    return datetime.now().strftime("%Y-%m")
def pay_date_for(month):
    y, m = int(month[:4]), int(month[5:])
    return date(y, m, min(PAY_DAY, calendar.monthrange(y, m)[1]))


def split(pool, count):
    """Equal split in whole cents. Returns (share_per_employee, remainder)."""
    if count <= 0:
        return 0.0, round(pool, 2)
    cents = round(pool * 100)
    per = cents // count
    return per / 100, (cents - per * count) / 100


def pool_info(con, month=None):
    month = month or cur_month()
    count = con.execute("SELECT COUNT(*) FROM users WHERE role='employee'").fetchone()[0]
    row = con.execute("SELECT * FROM bonus_pools WHERE month=?", (month,)).fetchone()
    pool = row["pool"] if row else 0.0
    share, remainder = split(pool, count)
    return {"count": count, "row": row, "pool": pool, "share": share,
            "distributed": round(share * count, 2), "remainder": remainder}


def sync_current_month(con):
    """Keep this month's payment rows in step with salaries + bonus share."""
    m = cur_month()
    info = pool_info(con, m)
    emps = con.execute("SELECT * FROM users WHERE role='employee'").fetchall()
    for e in emps:
        net = round(e["base_salary"] + info["share"] - e["deductions"], 2)
        con.execute("""
            INSERT INTO payments(user_id,month,base,bonus,deductions,net)
            VALUES(?,?,?,?,?,?)
            ON CONFLICT(user_id,month) DO UPDATE SET
              base=excluded.base, bonus=excluded.bonus,
              deductions=excluded.deductions, net=excluded.net
        """, (e["id"], m, e["base_salary"], info["share"], e["deductions"], net))


def next_code(con):
    r = con.execute("SELECT MAX(CAST(SUBSTR(emp_code,5) AS INTEGER)) m FROM users "
                    "WHERE emp_code LIKE 'EMP-%'").fetchone()
    return "EMP-%03d" % ((r["m"] or 0) + 1)


def page_list(page, pages):
    if pages <= 7:
        return list(range(1, pages + 1))
    keep = sorted({p for p in {1, 2, pages - 1, pages, page - 1, page, page + 1}
                   if 1 <= p <= pages})
    out, prev = [], 0
    for p in keep:
        if p - prev > 1:
            out.append(None)
        out.append(p)
        prev = p
    return out


def login_required(role=None):
    def deco(f):
        @wraps(f)
        def wrapper(*a, **k):
            if "uid" not in session:
                return redirect(url_for("login"))
            with db() as con:
                me = con.execute("SELECT * FROM users WHERE id=?", (session["uid"],)).fetchone()
            if not me:
                session.clear()
                return redirect(url_for("login"))
            if role and me["role"] != role:
                return redirect(url_for("home"))
            g.me = me
            return f(*a, **k)
        return wrapper
    return deco


@app.context_processor
def inject_me():
    return {"me": g.get("me")}


@app.template_filter("money")
def money(x):
    x = x or 0
    return "${:,.0f}".format(x) if abs(x - round(x)) < 0.005 else "${:,.2f}".format(x)


@app.template_filter("initials")
def initials(name):
    parts = (name or "").split()
    return "".join(p[0] for p in parts[:2]).upper() or "?"


@app.template_filter("month_label")
def month_label(m):
    return datetime.strptime(m, "%Y-%m").strftime("%B %Y")


@app.template_filter("long_date")
def long_date(s):
    d = datetime.strptime(s, "%Y-%m-%d")
    return "%s %d, %d" % (d.strftime("%B"), d.day, d.year)


def get_float(name, default=None):
    raw = request.form.get(name, "").strip()
    if raw == "" and default is not None:
        return default
    v = float(raw)
    if v < 0:
        raise ValueError
    return v


# -————————————————————— auth
@app.route("/")
def home():
    if "uid" not in session:
        return redirect(url_for("login"))
    return redirect(url_for("admin" if session.get("role") == "admin" else "dashboard"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        with db() as con:
            user = con.execute("SELECT * FROM users WHERE username=?",
                               (request.form.get("username", "").strip(),)).fetchone()
        if user and check_password_hash(user["password"], request.form.get("password", "")):
            session.clear()
            session["uid"] = user["id"]
            session["role"] = user["role"]
            session.permanent = bool(request.form.get("remember"))
            return redirect(url_for("home"))
        flash("Wrong username or password.")
        return redirect(url_for("login"))
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


# -————————————————————— employee
@app.route("/dashboard")
@login_required("employee")
def dashboard():
    m = cur_month()
    year = request.args.get("year") or m[:4]
    with db() as con:
        sync_current_month(con)
        info = pool_info(con, m)
        pay = con.execute("SELECT * FROM payments WHERE user_id=? AND month=?",
                          (g.me["id"], m)).fetchone()
        years = [r[0] for r in con.execute(
            "SELECT DISTINCT substr(month,1,4) FROM payments WHERE user_id=? ORDER BY 1 DESC",
            (g.me["id"],))]
        hist = con.execute("SELECT * FROM payments WHERE user_id=? AND month LIKE ? ORDER BY month DESC",
                           (g.me["id"], year + "%")).fetchall()
    if m[:4] not in years:
        years.insert(0, m[:4])
    y, mo = int(m[:4]), int(m[5:])
    last = calendar.monthrange(y, mo)[1]
    period = "%s 01 – %s %02d, %d" % (date(y, mo, 1).strftime("%b"), date(y, mo, 1).strftime("%b"), last, y)
    paid = info["row"] is not None
    history = [{"month": r["month"], "base": r["base"], "bonus": r["bonus"], "net": r["net"],
                "status": "Paid" if (r["month"] < m or paid) else "Pending"} for r in hist]
    return render_template("employee.html", u=g.me, pay=pay, info=info, month=m,
                           period=period, paid=paid, history=history,
                           years=years, year=year)


# -————————————————————— admin
@app.route("/admin")
@login_required("admin")
def admin():
    q = request.args.get("q","").strip()
    dept = request.args.get("dept", "").strip()
    with db() as con:
        sync_current_month(con)
        info = pool_info(con)
        sums = con.execute("SELECT COALESCE(SUM(base_salary),0) b, COALESCE(SUM(deductions),0) d "
                           "FROM users WHERE role='employee'").fetchone()
        total_payroll = round(sums["b"] + info["distributed"] - sums["d"], 2)
        depts = [r[0] for r in con.execute(
            "SELECT DISTINCT department FROM users WHERE role='employee' AND department!='' "
            "ORDER BY department")]
        where, params = "role='employee'", []
        if q:
            where += " AND (full_name LIKE ? OR emp_code LIKE ?)"
            params += ["%" + q + "%"] * 2
        if dept:
            where += " AND department=?"
            params.append(dept)
        total = con.execute("SELECT COUNT(*) FROM users WHERE " + where, params).fetchone()[0]
        pages = max(1, math.ceil(total / PER_PAGE))
        page = min(max(request.args.get("page", 1, type=int), 1), pages)
        rows = con.execute("SELECT * FROM users WHERE " + where + " ORDER BY id LIMIT ? OFFSET ?",
                           params + [PER_PAGE, (page - 1) * PER_PAGE]).fetchall()
    emps = []
    for r in rows:
        d = dict(r)
        d["bonus"] = info["share"]
        d["net"] = round(r["base_salary"] + info["share"] - r["deductions"], 2)
        emps.append(d)
    start = (page - 1) * PER_PAGE + 1 if total else 0
    return render_template("admin.html", emps=emps, info=info, total_payroll=total_payroll,
                           depts=depts, q=q, dept=dept, page=page, pages=pages,
                           page_nums=page_list(page, pages), total=total,
                           start=start, end=start + len(emps) - 1 if emps else 0,
                           month=cur_month())

@app.route("/admin/payroll")
@login_required("admin")
def admin_payroll():
    today = date.today()
    with db() as con:
        sync_current_month(con)
        rows = con.execute(
            "SELECT month, SUM(base) base, SUM(bonus) bonus, SUM(deductions) ded, "
            "SUM(net) net FROM payments GROUP BY month ORDER BY month DESC").fetchall()
    items = []
    for r in rows:
        d = pay_date_for(r["month"])
        items.append({"month": r["month"], "date": d.isoformat(), "base": r["base"],
                      "bonus": r["bonus"], "ded": r["ded"], "net": r["net"],
                      "paid": d <= today, "days_left": (d - today).days})
    return render_template("payroll.html", items=items, pay_day=PAY_DAY)

@app.route("/admin/employees/add", methods=["POST"])
@login_required("admin")
def add_employee():
    f = request.form
    try:
        base = get_float("base_salary")
        ded = get_float("deductions", 0.0)
    except ValueError:
        flash("Salary and deductions must be valid positive numbers.")
        return redirect(url_for("admin"))
    if len(f.get("password", "")) < 6:
        flash("Password must be at least 6 characters.")
        return redirect(url_for("admin"))
    with db() as con:
        try:
            con.execute("""INSERT INTO users(emp_code,username,password,role,full_name,department,
                           job_title,base_salary,deductions,payment_method,account_last4)
                           VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                        (next_code(con), f["username"].strip(), generate_password_hash(f["password"]),
                         "employee", f["full_name"].strip(), f.get("department", "").strip(),
                         f.get("job_title", "").strip(), base, ded,
                         f.get("payment_method", "Bank transfer").strip() or "Bank transfer",
                         f.get("account_last4", "").strip()[-4:]))
        except sqlite3.IntegrityError:
            flash("That username is already taken.")
            return redirect(url_for("admin"))
        sync_current_month(con)
    flash("Employee added.")
    return redirect(url_for("admin"))


@app.route("/admin/employees/<int:uid>/edit", methods=["POST"])
@login_required("admin")
def edit_employee(uid):
    f = request.form
    try:
        base = get_float("base_salary")
        ded = get_float("deductions", 0.0)
    except ValueError:
        flash("Salary and deductions must be valid positive numbers.")
        return redirect(url_for("admin"))
    with db() as con:
        try:
            con.execute("""UPDATE users SET username=?, full_name=?, department=?, job_title=?,
                           base_salary=?, deductions=?, payment_method=?, account_last4=?
                           WHERE id=? AND role='employee'""",
                        (f["username"].strip(), f["full_name"].strip(), f.get("department", "").strip(),
                         f.get("job_title", "").
                         strip(), base, ded,
                         f.get("payment_method", "Bank transfer").strip() or "Bank transfer",
                         f.get("account_last4", "").strip()[-4:], uid))
            if f.get("password"):
                if len(f["password"]) < 6:
                    flash("Password must be at least 6 characters.")
                    return redirect(url_for("admin"))
                con.execute("UPDATE users SET password=? WHERE id=? AND role='employee'",
                            (generate_password_hash(f["password"]), uid))
        except sqlite3.IntegrityError:
            flash("That username is already taken.")
            return redirect(url_for("admin"))
        sync_current_month(con)
    flash("Employee updated.")
    return redirect(url_for("admin"))


@app.route("/admin/employees/<int:uid>/delete", methods=["POST"])
@login_required("admin")
def delete_employee(uid):
    with db() as con:
        con.execute("DELETE FROM users WHERE id=? AND role='employee'", (uid,))
        con.execute("DELETE FROM payments WHERE user_id=?", (uid,))
        sync_current_month(con)
    flash("Employee deleted.")
    return redirect(url_for("admin"))


@app.route("/admin/bonus", methods=["POST"])
@login_required("admin")
def distribute_bonus():
    try:
        pool = get_float("pool")
    except ValueError:
        flash("Bonus pool must be a valid positive number.")
        return redirect(url_for("admin"))
    with db() as con:
        count = con.execute("SELECT COUNT(*) FROM users WHERE role='employee'").fetchone()[0]
        if count == 0:
            flash("Add employees first.")
            return redirect(url_for("admin"))
        con.execute("""INSERT INTO bonus_pools(month,pool,applied_at) VALUES(?,?,?)
                       ON CONFLICT(month) DO UPDATE SET pool=excluded.pool, applied_at=excluded.applied_at""",
                    (cur_month(), pool, date.today().isoformat()))
        sync_current_month(con)
        share, _ = split(pool, count)
    flash("Bonus applied: %s per employee." % money(share))
    return redirect(url_for("admin"))


if __name__ == "__main__":
    init_db()
    app.run(debug=True)