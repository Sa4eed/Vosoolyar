from fastapi import FastAPI, HTTPException, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, FileResponse
from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime, date
import os
import sqlite3
import csv
import io
import shutil


# -------------------- تنظیمات اصلی --------------------

DB = os.getenv("DB_PATH", "vosoolyar.db")

app = FastAPI(
    title="VosoolYar API",
    description="سرویس مدیریت و وصول مطالبات وصول‌یار",
    version="3.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"]
)


def now():
    return datetime.now().isoformat(timespec="seconds")


def conn():
    db = sqlite3.connect(DB)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return db


# -------------------- ساخت و اصلاح دیتابیس --------------------

def init_db():
    with conn() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS customers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            phone TEXT DEFAULT '',
            business TEXT DEFAULT '',
            notes TEXT DEFAULT '',
            created_at TEXT DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS invoices (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_id INTEGER,
            customer TEXT NOT NULL,
            amount REAL NOT NULL,
            paid REAL NOT NULL DEFAULT 0,
            due_date TEXT NOT NULL,
            description TEXT DEFAULT '',
            promised_date TEXT DEFAULT '',
            status TEXT DEFAULT 'open',
            created_at TEXT DEFAULT '',
            updated_at TEXT DEFAULT '',
            FOREIGN KEY(customer_id) REFERENCES customers(id)
                ON DELETE SET NULL
        );

        CREATE TABLE IF NOT EXISTS payments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            invoice_id INTEGER NOT NULL,
            amount REAL NOT NULL,
            note TEXT DEFAULT '',
            paid_at TEXT DEFAULT '',
            user_id INTEGER,
            FOREIGN KEY(invoice_id) REFERENCES invoices(id)
                ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS activity (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            action TEXT NOT NULL,
            detail TEXT DEFAULT '',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            role TEXT DEFAULT 'employee',
            created_at TEXT DEFAULT ''
        );
        """)

        # اصلاح جدول مشتریان در دیتابیس‌های قدیمی
        customer_cols = {
            r["name"] for r in
            db.execute("PRAGMA table_info(customers)").fetchall()
        }

        if "phone" not in customer_cols:
            db.execute("ALTER TABLE customers ADD COLUMN phone TEXT DEFAULT ''")
        if "business" not in customer_cols:
            db.execute("ALTER TABLE customers ADD COLUMN business TEXT DEFAULT ''")
        if "notes" not in customer_cols:
            db.execute("ALTER TABLE customers ADD COLUMN notes TEXT DEFAULT ''")
        if "created_at" not in customer_cols:
            db.execute("ALTER TABLE customers ADD COLUMN created_at TEXT DEFAULT ''")

        # اصلاح جدول فاکتورها
        invoice_cols = {
            r["name"] for r in
            db.execute("PRAGMA table_info(invoices)").fetchall()
        }

        migrations = {
            "customer_id": "INTEGER",
            "promised_date": "TEXT DEFAULT ''",
            "status": "TEXT DEFAULT 'open'",
            "created_at": "TEXT DEFAULT ''",
            "updated_at": "TEXT DEFAULT ''",
            "description": "TEXT DEFAULT ''",
            "paid": "REAL DEFAULT 0"
        }

        for name, definition in migrations.items():
            if name not in invoice_cols:
                db.execute(
                    f"ALTER TABLE invoices ADD COLUMN {name} {definition}"
                )

        db.execute(
            "UPDATE invoices SET paid=0 WHERE paid IS NULL"
        )
        db.execute(
            "UPDATE invoices SET created_at=? WHERE created_at IS NULL OR created_at=''",
            (now(),)
        )
        db.execute(
            "UPDATE invoices SET updated_at=? WHERE updated_at IS NULL OR updated_at=''",
            (now(),)
        )
        db.execute("""
            UPDATE invoices
            SET status=CASE
                WHEN paid >= amount THEN 'paid'
                ELSE 'open'
            END
        """)

        # اصلاح جدول پرداخت‌ها
        payment_cols = {
            r["name"] for r in
            db.execute("PRAGMA table_info(payments)").fetchall()
        }

        if "note" not in payment_cols:
            db.execute("ALTER TABLE payments ADD COLUMN note TEXT DEFAULT ''")
        if "paid_at" not in payment_cols:
            db.execute("ALTER TABLE payments ADD COLUMN paid_at TEXT DEFAULT ''")
        if "user_id" not in payment_cols:
            db.execute("ALTER TABLE payments ADD COLUMN user_id INTEGER")

        db.execute(
            "UPDATE payments SET paid_at=? WHERE paid_at IS NULL OR paid_at=''",
            (now(),)
        )

        # اصلاح جدول کاربران قدیمی، بدون استفاده از رمز عبور
        user_cols = {
            r["name"] for r in
            db.execute("PRAGMA table_info(users)").fetchall()
        }

        if "role" not in user_cols:
            db.execute("ALTER TABLE users ADD COLUMN role TEXT DEFAULT 'employee'")
        if "created_at" not in user_cols:
            db.execute("ALTER TABLE users ADD COLUMN created_at TEXT DEFAULT ''")


init_db()


# -------------------- مدل اطلاعات --------------------

class CustomerIn(BaseModel):
    name: str
    phone: str = ""
    business: str = ""
    notes: str = ""


class InvoiceIn(BaseModel):
    customer: str
    amount: float = Field(gt=0)
    due_date: str
    description: str = ""
    customer_id: Optional[int] = None
    promised_date: str = ""


class PaymentIn(BaseModel):
    amount: float = Field(gt=0)
    note: str = ""


class UserIn(BaseModel):
    username: str
    role: str = "employee"


# -------------------- ثبت فعالیت --------------------

def log(action, detail=""):
    with conn() as db:
        db.execute(
            "INSERT INTO activity(action, detail, created_at) VALUES(?,?,?)",
            (action, detail, now())
        )


# -------------------- صفحه اصلی و سلامت سرویس --------------------

@app.get("/")
def home():
    return {
        "service": "VosoolYar API",
        "status": "online",
        "version": "3.0",
        "authentication": "disabled",
        "docs": "/docs"
    }


@app.get("/health")
def health():
    return {"ok": True}


# -------------------- مشتریان --------------------

@app.get("/customers")
def get_customers():
    with conn() as db:
        rows = db.execute(
            "SELECT * FROM customers ORDER BY id DESC"
        ).fetchall()
        return [dict(r) for r in rows]


@app.post("/customers")
def add_customer(data: CustomerIn):
    with conn() as db:
        cur = db.execute("""
            INSERT INTO customers(name, phone, business, notes, created_at)
            VALUES(?,?,?,?,?)
        """, (
            data.name,
            data.phone,
            data.business,
            data.notes,
            now()
        ))
        customer_id = cur.lastrowid

    log("ثبت مشتری", data.name)
    return {"ok": True, "id": customer_id}


@app.put("/customers/{customer_id}")
def edit_customer(customer_id: int, data: CustomerIn):
    with conn() as db:
        cur = db.execute("""
            UPDATE customers
            SET name=?, phone=?, business=?, notes=?
            WHERE id=?
        """, (
            data.name,
            data.phone,
            data.business,
            data.notes,
            customer_id
        ))

        if cur.rowcount == 0:
            raise HTTPException(404, "مشتری پیدا نشد")

        db.execute(
            "UPDATE invoices SET customer=? WHERE customer_id=?",
            (data.name, customer_id)
        )

    log("ویرایش مشتری", data.name)
    return {"ok": True}


@app.delete("/customers/{customer_id}")
def delete_customer(customer_id: int):
    with conn() as db:
        cur = db.execute(
            "DELETE FROM customers WHERE id=?",
            (customer_id,)
        )

        if cur.rowcount == 0:
            raise HTTPException(404, "مشتری پیدا نشد")

    log("حذف مشتری", str(customer_id))
    return {"ok": True}


# -------------------- فاکتورها --------------------

@app.get("/invoices")
def get_invoices():
    with conn() as db:
        rows = db.execute("""
            SELECT
                i.*,
                COALESCE(c.phone, '') AS customer_phone,
                COALESCE(i.amount-i.paid, 0) AS remaining,
                COALESCE(i.paid, 0) AS total_paid
            FROM invoices i
            LEFT JOIN customers c ON c.id=i.customer_id
            ORDER BY i.id DESC
        """).fetchall()

        return [dict(r) for r in rows]


@app.post("/invoices")
def add_invoice(data: InvoiceIn):
    with conn() as db:
        if data.customer_id is not None:
            customer = db.execute(
                "SELECT name FROM customers WHERE id=?",
                (data.customer_id,)
            ).fetchone()

            if not customer:
                raise HTTPException(404, "مشتری انتخاب‌شده پیدا نشد")

        cur = db.execute("""
            INSERT INTO invoices(
                customer_id, customer, amount, paid,
                due_date, description, promised_date,
                status, created_at, updated_at
            )
            VALUES(?,?,?,?,?,?,?,?,?,?)
        """, (
            data.customer_id,
            data.customer,
            data.amount,
            0,
            data.due_date,
            data.description,
            data.promised_date,
            "open",
            now(),
            now()
        ))

        invoice_id = cur.lastrowid

    log("ثبت فاکتور", f"فاکتور شماره {invoice_id} برای {data.customer}")
    return {"ok": True, "id": invoice_id}


@app.put("/invoices/{invoice_id}")
def edit_invoice(invoice_id: int, data: InvoiceIn):
    with conn() as db:
        row = db.execute(
            "SELECT paid FROM invoices WHERE id=?",
            (invoice_id,)
        ).fetchone()

        if not row:
            raise HTTPException(404, "فاکتور پیدا نشد")

        if data.amount < row["paid"]:
            raise HTTPException(
                400,
                "مبلغ فاکتور نمی‌تواند از مبلغ پرداخت‌شده کمتر باشد"
            )

        if data.customer_id is not None:
            customer = db.execute(
                "SELECT id FROM customers WHERE id=?",
                (data.customer_id,)
            ).fetchone()

            if not customer:
                raise HTTPException(404, "مشتری پیدا نشد")

        db.execute("""
            UPDATE invoices
            SET customer_id=?, customer=?, amount=?,
                due_date=?, description=?, promised_date=?,
                status=?, updated_at=?
            WHERE id=?
        """, (
            data.customer_id,
            data.customer,
            data.amount,
            data.due_date,
            data.description,
            data.promised_date,
            "paid" if data.amount <= row["paid"] else "open",
            now(),
            invoice_id
        ))

    log("ویرایش فاکتور", str(invoice_id))
    return {"ok": True}


@app.delete("/invoices/{invoice_id}")
def delete_invoice(invoice_id: int):
    with conn() as db:
        row = db.execute(
            "SELECT id FROM invoices WHERE id=?",
            (invoice_id,)
        ).fetchone()

        if not row:
            raise HTTPException(404, "فاکتور پیدا نشد")

        db.execute(
            "DELETE FROM payments WHERE invoice_id=?",
            (invoice_id,)
        )
        db.execute(
            "DELETE FROM invoices WHERE id=?",
            (invoice_id,)
        )

    log("حذف فاکتور", str(invoice_id))
    return {"ok": True}


# -------------------- ثبت پرداخت --------------------

@app.post("/invoices/{invoice_id}/payments")
def add_payment(invoice_id: int, data: PaymentIn):
    with conn() as db:
        row = db.execute(
            "SELECT amount, paid FROM invoices WHERE id=?",
            (invoice_id,)
        ).fetchone()

        if not row:
            raise HTTPException(404, "فاکتور پیدا نشد")

        remaining = row["amount"] - row["paid"]

        if data.amount > remaining + 0.001:
            raise HTTPException(
                400,
                "مبلغ پرداخت بیشتر از مانده فاکتور است"
            )

        paid = row["paid"] + data.amount

        payment_cols = {
            r["name"] for r in
            db.execute("PRAGMA table_info(payments)").fetchall()
        }

        fields = ["invoice_id", "amount", "note", "paid_at"]
        values = [invoice_id, data.amount, data.note, now()]

        # سازگاری با دیتابیس‌های قدیمی
        if "payment_date" in payment_cols:
            fields.append("payment_date")
            values.append(now())

        placeholders = ",".join(["?"] * len(fields))
        field_names = ",".join(fields)

        db.execute(
            f"INSERT INTO payments({field_names}) VALUES({placeholders})",
            values
        )

        db.execute("""
            UPDATE invoices
            SET paid=?, status=?, updated_at=?
            WHERE id=?
        """, (
            paid,
            "paid" if paid >= row["amount"] else "open",
            now(),
            invoice_id
        ))

    log("ثبت دریافت", f"فاکتور {invoice_id} - مبلغ {data.amount}")

    return {
        "ok": True,
        "paid": paid,
        "total_paid": paid,
        "remaining": row["amount"] - paid
    }


@app.get("/invoices/{invoice_id}/payments")
def payment_history(invoice_id: int):
    with conn() as db:
        invoice = db.execute(
            "SELECT id FROM invoices WHERE id=?",
            (invoice_id,)
        ).fetchone()

        if not invoice:
            raise HTTPException(404, "فاکتور پیدا نشد")

        rows = db.execute("""
            SELECT * FROM payments
            WHERE invoice_id=?
            ORDER BY id DESC
        """, (invoice_id,)).fetchall()

        return [dict(r) for r in rows]


# -------------------- داشبورد و آمار --------------------

@app.get("/summary")
def summary():
    with conn() as db:
        r = db.execute("""
            SELECT
                COALESCE(SUM(amount),0) AS total_amount,
                COALESCE(SUM(paid),0) AS total_paid,
                COUNT(*) AS invoice_count
            FROM invoices
        """).fetchone()

        customer_count = db.execute(
            "SELECT COUNT(*) FROM customers"
        ).fetchone()[0]

    total = float(r["total_amount"])
    paid = float(r["total_paid"])

    return {
        "total_amount": total,
        "total_receivables": total,
        "total_paid": paid,
        "remaining": total - paid,
        "invoice_count": r["invoice_count"],
        "customer_count": customer_count,
        "collection_rate": round(
            paid / total * 100 if total else 0,
            1
        )
    }


# -------------------- هشدار سررسید --------------------

@app.get("/alerts")
def alerts():
    today = date.today()

    with conn() as db:
        rows = db.execute("""
            SELECT * FROM invoices
            WHERE amount > paid
            ORDER BY due_date
        """).fetchall()

    result = []

    for row in rows:
        item = dict(row)

        try:
            due = date.fromisoformat(item["due_date"])
        except (ValueError, TypeError):
            continue

        days = (due - today).days

        if days < 0:
            kind = "معوق"
            label = f"{abs(days)} روز از سررسید گذشته"
        elif days <= 7:
            kind = "نزدیک سررسید"
            label = f"{days} روز تا سررسید"
        else:
            continue

        result.append({
            "id": item["id"],
            "customer": item["customer"],
            "remaining": item["amount"] - item["paid"],
            "due_date": item["due_date"],
            "kind": kind,
            "label": label
        })

    return result


# -------------------- پیش‌بینی جریان مطالبات --------------------

@app.get("/forecast")
def forecast():
    with conn() as db:
        rows = db.execute("""
            SELECT due_date, amount-paid AS remaining
            FROM invoices
            WHERE amount > paid
        """).fetchall()

    buckets = {}

    for row in rows:
        month = (row["due_date"] or "")[:7]

        if not month:
            continue

        buckets[month] = buckets.get(month, 0) + row["remaining"]

    return [
        {"month": month, "expected": round(amount, 2)}
        for month, amount in sorted(buckets.items())
    ]


# -------------------- گزارش فعالیت --------------------

@app.get("/activity")
def activity():
    with conn() as db:
        rows = db.execute("""
            SELECT * FROM activity
            ORDER BY id DESC
            LIMIT 300
        """).fetchall()

        return [dict(r) for r in rows]


# -------------------- مدیریت کاربران بدون رمز عبور --------------------

@app.get("/users")
def get_users():
    with conn() as db:
        rows = db.execute("""
            SELECT id, username, role, created_at
            FROM users
            ORDER BY id DESC
        """).fetchall()

        return [dict(r) for r in rows]


@app.post("/users")
def add_user(data: UserIn):
    if data.role not in ("admin", "employee"):
        raise HTTPException(400, "نقش کاربر نامعتبر است")

    with conn() as db:
        try:
            cur = db.execute("""
                INSERT INTO users(username, role, created_at)
                VALUES(?,?,?)
            """, (data.username, data.role, now()))
            user_id = cur.lastrowid
        except sqlite3.IntegrityError:
            raise HTTPException(409, "این نام کاربری قبلاً ثبت شده است")

    log("افزودن کاربر", data.username)
    return {"ok": True, "id": user_id}


@app.delete("/users/{user_id}")
def delete_user(user_id: int):
    with conn() as db:
        cur = db.execute(
            "DELETE FROM users WHERE id=?",
            (user_id,)
        )

        if cur.rowcount == 0:
            raise HTTPException(404, "کاربر پیدا نشد")

    log("حذف کاربر", str(user_id))
    return {"ok": True}


# -------------------- خروجی گزارش CSV --------------------

@app.get("/report.csv")
def report_csv():
    with conn() as db:
        rows = db.execute("""
            SELECT
                id,
                customer,
                amount,
                paid,
                amount-paid AS remaining,
                due_date,
                promised_date,
                description
            FROM invoices
            ORDER BY id DESC
        """).fetchall()

    output = io.StringIO()
    writer = csv.writer(output)

    writer.writerow([
        "شناسه",
        "مشتری",
        "مبلغ فاکتور",
        "پرداخت‌شده",
        "مانده",
        "سررسید",
        "وعده پرداخت",
        "توضیحات"
    ])

    for row in rows:
        writer.writerow(list(row))

    content = "\ufeff" + output.getvalue()

    return StreamingResponse(
        iter([content.encode("utf-8-sig")]),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition":
            "attachment; filename=vosoolyar-report.csv"
        }
    )


# -------------------- پشتیبان‌گیری --------------------

@app.get("/backup")
def backup():
    if not os.path.exists(DB):
        raise HTTPException(404, "فایل دیتابیس پیدا نشد")

    return FileResponse(
        DB,
        filename="vosoolyar-backup.db",
        media_type="application/octet-stream"
    )


# -------------------- بازیابی پشتیبان --------------------

@app.post("/restore")
async def restore(file: UploadFile = File(...)):
    filename = (file.filename or "").lower()

    if not filename.endswith((".db", ".sqlite", ".sqlite3")):
        raise HTTPException(
            400,
            "فقط فایل پشتیبان دیتابیس پذیرفته می‌شود"
        )

    content = await file.read()

    if len(content) > 30 * 1024 * 1024:
        raise HTTPException(413, "حجم فایل بیشتر از ۳۰ مگابایت است")

    temp = DB + ".restore"

    try:
        with open(temp, "wb") as f:
            f.write(content)

        test = sqlite3.connect(temp)
        check = test.execute("PRAGMA integrity_check").fetchone()[0]
        test.close()

        if check != "ok":
            raise ValueError("Invalid database")

        # فایل فعلی قبل از جایگزینی نگهداری می‌شود
        if os.path.exists(DB):
            shutil.copy2(DB, DB + ".before_restore")

        shutil.copy2(temp, DB)
        os.remove(temp)

        init_db()

    except Exception:
        if os.path.exists(temp):
            os.remove(temp)

        raise HTTPException(
            400,
            "فایل پشتیبان معتبر نیست یا بازیابی انجام نشد"
        )

    log("بازیابی پشتیبان", file.filename or "backup")
    return {"ok": True, "message": "بازیابی انجام شد"}
