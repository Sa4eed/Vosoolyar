
from fastapi import FastAPI, HTTPException, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, FileResponse
from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime, date
import sqlite3
import os
import csv
import io
import shutil

DB = os.getenv("DB_PATH", "vosoolyar.db")

app = FastAPI(title="VosoolYar API", version="3.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


def now():
    return datetime.now().isoformat(timespec="seconds")


def conn():
    db = sqlite3.connect(DB)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return db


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
            paid REAL DEFAULT 0,
            due_date TEXT NOT NULL,
            description TEXT DEFAULT '',
            promised_date TEXT DEFAULT '',
            status TEXT DEFAULT 'open',
            created_at TEXT DEFAULT '',
            updated_at TEXT DEFAULT '',
            FOREIGN KEY(customer_id)
                REFERENCES customers(id) ON DELETE SET NULL
        );

        CREATE TABLE IF NOT EXISTS payments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            invoice_id INTEGER NOT NULL,
            amount REAL NOT NULL,
            note TEXT DEFAULT '',
            paid_at TEXT NOT NULL,
            FOREIGN KEY(invoice_id)
                REFERENCES invoices(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS activity (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            action TEXT NOT NULL,
            detail TEXT DEFAULT '',
            created_at TEXT NOT NULL
        );
        """)

        columns = {
            row["name"]
            for row in db.execute("PRAGMA table_info(invoices)")
        }

        migrations = {
            "customer_id": "INTEGER",
            "promised_date": "TEXT DEFAULT ''",
            "status": "TEXT DEFAULT 'open'",
            "created_at": "TEXT DEFAULT ''",
            "updated_at": "TEXT DEFAULT ''"
        }

        for name, definition in migrations.items():
            if name not in columns:
                db.execute(
                    f"ALTER TABLE invoices ADD COLUMN {name} {definition}"
                )

        db.execute(
            "UPDATE invoices SET created_at=? "
            "WHERE created_at IS NULL OR created_at=''",
            (now(),)
        )
        db.execute(
            "UPDATE invoices SET updated_at=? "
            "WHERE updated_at IS NULL OR updated_at=''",
            (now(),)
        )

        payment_columns = {
            row["name"]
            for row in db.execute("PRAGMA table_info(payments)")
        }

        if "note" not in payment_columns:
            db.execute("ALTER TABLE payments ADD COLUMN note TEXT DEFAULT ''")

        if "paid_at" not in payment_columns:
            db.execute(
                "ALTER TABLE payments ADD COLUMN paid_at TEXT DEFAULT ''"
            )


init_db()


def log(action, detail=""):
    with conn() as db:
        db.execute(
            "INSERT INTO activity(action,detail,created_at) VALUES(?,?,?)",
            (action, detail, now())
        )


class CustomerIn(BaseModel):
    name: str = Field(min_length=1)
    phone: str = ""
    business: str = ""
    notes: str = ""


class InvoiceIn(BaseModel):
    customer: str = Field(min_length=1)
    amount: float = Field(gt=0)
    due_date: str
    description: str = ""
    customer_id: Optional[int] = None
    promised_date: str = ""


class PaymentIn(BaseModel):
    amount: float = Field(gt=0)
    note: str = ""


@app.get("/")
def home():
    return {
        "message": "VosoolYar API is running",
        "version": "3.0",
        "docs": "/docs"
    }


@app.get("/health")
def health():
    return {"ok": True}


# ---------------- CUSTOMERS ----------------

@app.get("/customers")
def get_customers():
    with conn() as db:
        return [
            dict(row) for row in db.execute(
                "SELECT * FROM customers ORDER BY id DESC"
            )
        ]


@app.post("/customers")
def add_customer(data: CustomerIn):
    with conn() as db:
        cur = db.execute("""
            INSERT INTO customers(name,phone,business,notes,created_at)
            VALUES(?,?,?,?,?)
        """, (
            data.name, data.phone, data.business,
            data.notes, now()
        ))
        customer_id = cur.lastrowid

    log("ثبت مشتری", data.name)
    return {"ok": True, "id": customer_id}


@app.put("/customers/{cid}")
def edit_customer(cid: int, data: CustomerIn):
    with conn() as db:
        cur = db.execute("""
            UPDATE customers
            SET name=?,phone=?,business=?,notes=?
            WHERE id=?
        """, (
            data.name, data.phone, data.business,
            data.notes, cid
        ))

        if not cur.rowcount:
            raise HTTPException(404, "مشتری پیدا نشد")

        db.execute(
            "UPDATE invoices SET customer=? WHERE customer_id=?",
            (data.name, cid)
        )

    log("ویرایش مشتری", data.name)
    return {"ok": True}


@app.delete("/customers/{cid}")
def delete_customer(cid: int):
    with conn() as db:
        cur = db.execute(
            "DELETE FROM customers WHERE id=?",
            (cid,)
        )
        if not cur.rowcount:
            raise HTTPException(404, "مشتری پیدا نشد")

    log("حذف مشتری", str(cid))
    return {"ok": True}


# ---------------- INVOICES ----------------

@app.get("/invoices")
def get_invoices():
    with conn() as db:
        return [
            dict(row) for row in db.execute("""
                SELECT i.*, COALESCE(c.phone,'') AS customer_phone
                FROM invoices i
                LEFT JOIN customers c ON c.id=i.customer_id
                ORDER BY i.id DESC
            """)
        ]


@app.post("/invoices")
def add_invoice(data: InvoiceIn):
    if data.customer_id is not None:
        with conn() as db:
            customer = db.execute(
                "SELECT name FROM customers WHERE id=?",
                (data.customer_id,)
            ).fetchone()

            if not customer:
                raise HTTPException(404, "مشتری پیدا نشد")

    with conn() as db:
        cur = db.execute("""
            INSERT INTO invoices(
                customer_id,customer,amount,paid,due_date,
                promised_date,description,status,created_at,updated_at
            )
            VALUES(?,?,?,?,?,?,?,?,?,?)
        """, (
            data.customer_id, data.customer, data.amount, 0,
            data.due_date, data.promised_date, data.description,
            "open", now(), now()
        ))
        invoice_id = cur.lastrowid

    log("ثبت فاکتور", f"#{invoice_id} {data.customer}")
    return {"ok": True, "id": invoice_id}


@app.put("/invoices/{iid}")
def edit_invoice(iid: int, data: InvoiceIn):
    with conn() as db:
        row = db.execute(
            "SELECT paid FROM invoices WHERE id=?",
            (iid,)
        ).fetchone()

        if not row:
            raise HTTPException(404, "فاکتور پیدا نشد")

        if data.amount < row["paid"]:
            raise HTTPException(
                400,
                "مبلغ فاکتور نمی‌تواند از مبلغ پرداخت‌شده کمتر باشد"
            )

        db.execute("""
            UPDATE invoices
            SET customer_id=?,customer=?,amount=?,due_date=?,
                promised_date=?,description=?,status=?,updated_at=?
            WHERE id=?
        """, (
            data.customer_id, data.customer, data.amount,
            data.due_date, data.promised_date, data.description,
            "paid" if data.amount <= row["paid"] else "open",
            now(), iid
        ))

    log("ویرایش فاکتور", str(iid))
    return {"ok": True}


@app.delete("/invoices/{iid}")
def delete_invoice(iid: int):
    with conn() as db:
        cur = db.execute(
            "DELETE FROM invoices WHERE id=?",
            (iid,)
        )
        if not cur.rowcount:
            raise HTTPException(404, "فاکتور پیدا نشد")

    log("حذف فاکتور", str(iid))
    return {"ok": True}


# ---------------- PAYMENTS ----------------

@app.post("/invoices/{iid}/payments")
def add_payment(iid: int, data: PaymentIn):
    with conn() as db:
        row = db.execute(
            "SELECT amount,paid FROM invoices WHERE id=?",
            (iid,)
        ).fetchone()

        if not row:
            raise HTTPException(404, "فاکتور پیدا نشد")

        remaining = row["amount"] - row["paid"]

        if data.amount > remaining + 0.001:
            raise HTTPException(
                400,
                "مبلغ پرداخت بیشتر از مانده بدهی است"
            )

        paid = row["paid"] + data.amount

        db.execute("""
            INSERT INTO payments(invoice_id,amount,note,paid_at)
            VALUES(?,?,?,?)
        """, (iid, data.amount, data.note, now()))

        db.execute("""
            UPDATE invoices
            SET paid=?,status=?,updated_at=?
            WHERE id=?
        """, (
            paid,
            "paid" if paid >= row["amount"] else "open",
            now(), iid
        ))

        remaining = row["amount"] - paid

    log("ثبت دریافت", f"فاکتور #{iid} مبلغ {data.amount}")
    return {
        "ok": True,
        "paid": paid,
        "remaining": remaining
    }


@app.get("/invoices/{iid}/payments")
def payment_history(iid: int):
    with conn() as db:
        invoice = db.execute(
            "SELECT id FROM invoices WHERE id=?",
            (iid,)
        ).fetchone()

        if not invoice:
            raise HTTPException(404, "فاکتور پیدا نشد")

        return [
            dict(row) for row in db.execute("""
                SELECT * FROM payments
                WHERE invoice_id=?
                ORDER BY id DESC
            """, (iid,))
        ]


# ---------------- DASHBOARD ----------------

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

        customers = db.execute(
            "SELECT COUNT(*) FROM customers"
        ).fetchone()[0]

    total = float(r["total_amount"])
    paid = float(r["total_paid"])

    return {
        "total_amount": total,
        "total_paid": paid,
        "remaining": total - paid,
        "invoice_count": r["invoice_count"],
        "customer_count": customers,
        "collection_rate": round(
            paid / total * 100 if total else 0, 1
        )
    }


# ---------------- ALERTS ----------------

@app.get("/alerts")
def alerts():
    today = date.today()

    with conn() as db:
        rows = [
            dict(row) for row in db.execute("""
                SELECT * FROM invoices
                WHERE amount>paid
                ORDER BY due_date
            """)
        ]

    result = []

    for row in rows:
        try:
            due = date.fromisoformat(row["due_date"])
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
            "id": row["id"],
            "customer": row["customer"],
            "remaining": row["amount"] - row["paid"],
            "due_date": row["due_date"],
            "kind": kind,
            "label": label
        })

    return result


# ---------------- FORECAST ----------------

@app.get("/forecast")
def forecast():
    with conn() as db:
        rows = [
            dict(row) for row in db.execute("""
                SELECT due_date, amount-paid AS remaining
                FROM invoices
                WHERE amount>paid
            """)
        ]

    buckets = {}

    for row in rows:
        month = row["due_date"][:7]
        buckets[month] = buckets.get(month, 0) + row["remaining"]

    return [
        {"month": month, "expected": round(amount, 2)}
        for month, amount in sorted(buckets.items())
    ]


# ---------------- ACTIVITY ----------------

@app.get("/activity")
def activity():
    with conn() as db:
        return [
            dict(row) for row in db.execute("""
                SELECT * FROM activity
                ORDER BY id DESC LIMIT 300
            """)
        ]


# ---------------- REPORT ----------------

@app.get("/report.csv")
def report():
    with conn() as db:
        rows = db.execute("""
            SELECT id,customer,amount,paid,
                amount-paid AS remaining,
                due_date,promised_date,description
            FROM invoices
            ORDER BY id DESC
        """).fetchall()

    output = io.StringIO()
    writer = csv.writer(output)

    writer.writerow([
        "شناسه", "مشتری", "مبلغ", "پرداخت‌شده",
        "مانده", "سررسید", "وعده پرداخت", "توضیحات"
    ])

    for row in rows:
        writer.writerow(list(row))

    data = "\ufeff" + output.getvalue()

    return StreamingResponse(
        iter([data.encode("utf-8")]),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition":
            "attachment; filename=vosoolyar-report.csv"
        }
    )


# ---------------- BACKUP ----------------

@app.get("/backup")
def backup():
    if not os.path.exists(DB):
        raise HTTPException(404, "فایل دیتابیس پیدا نشد")

    return FileResponse(
        DB,
        filename="vosoolyar-backup.db",
        media_type="application/octet-stream"
    )


@app.post("/restore")
async def restore(file: UploadFile = File(...)):
    filename = (file.filename or "").lower()

    if not filename.endswith((".db", ".sqlite", ".sqlite3")):
        raise HTTPException(400, "فایل پشتیبان معتبر نیست")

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
            raise ValueError("invalid database")

        # Ensure the restored database has the required tables.
        test = sqlite3.connect(temp)
        tables = {
            row[0] for row in test.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        test.close()

        if not {"customers", "invoices", "payments"}.issubset(tables):
            raise ValueError("missing tables")

        shutil.copyfile(temp, DB)

    except Exception:
        if os.path.exists(temp):
            os.remove(temp)
        raise HTTPException(400, "فایل پشتیبان قابل بازیابی نیست")

    finally:
        if os.path.exists(temp):
            os.remove(temp)

    return {"ok": True, "message": "بازیابی انجام شد"}
