
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional
import sqlite3
import csv
import io
from fastapi.responses import StreamingResponse

app = FastAPI(title="VosoolYar API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

def connect():
    db = sqlite3.connect("vosoolyar.db")
    db.row_factory = sqlite3.Row
    return db

def setup():
    with connect() as db:
        db.execute("""
        CREATE TABLE IF NOT EXISTS customers(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            phone TEXT DEFAULT '',
            business TEXT DEFAULT '',
            notes TEXT DEFAULT ''
        )
        """)

        db.execute("""
        CREATE TABLE IF NOT EXISTS invoices(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer TEXT NOT NULL,
            amount REAL NOT NULL,
            paid REAL DEFAULT 0,
            due_date TEXT,
            description TEXT DEFAULT ''
        )
        """)

        columns = [r["name"] for r in db.execute(
            "PRAGMA table_info(invoices)"
        ).fetchall()]

        if "customer_id" not in columns:
            db.execute("ALTER TABLE invoices ADD COLUMN customer_id INTEGER")
        if "promised_date" not in columns:
            db.execute("ALTER TABLE invoices ADD COLUMN promised_date TEXT DEFAULT ''")

        db.execute("""
        CREATE TABLE IF NOT EXISTS payments(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            invoice_id INTEGER NOT NULL,
            amount REAL NOT NULL,
            payment_date TEXT DEFAULT CURRENT_TIMESTAMP
        )
        """)

setup()

class Customer(BaseModel):
    name: str
    phone: str = ""
    business: str = ""
    notes: str = ""

class Invoice(BaseModel):
    customer: str
    amount: float
    due_date: str
    description: str = ""
    customer_id: Optional[int] = None
    promised_date: str = ""

class Payment(BaseModel):
    amount: float

@app.get("/")
def home():
    return {"message": "VosoolYar API is running", "docs": "/docs"}

@app.get("/customers")
def get_customers():
    with connect() as db:
        return [dict(r) for r in db.execute(
            "SELECT * FROM customers ORDER BY id DESC"
        ).fetchall()]

@app.post("/customers")
def add_customer(c: Customer):
    with connect() as db:
        cur = db.execute(
            "INSERT INTO customers(name,phone,business,notes) VALUES(?,?,?,?)",
            (c.name, c.phone, c.business, c.notes)
        )
        return {"id": cur.lastrowid, "message": "Customer added"}

@app.put("/customers/{customer_id}")
def edit_customer(customer_id: int, c: Customer):
    with connect() as db:
        cur = db.execute(
            "UPDATE customers SET name=?,phone=?,business=?,notes=? WHERE id=?",
            (c.name, c.phone, c.business, c.notes, customer_id)
        )
        if not cur.rowcount:
            raise HTTPException(404, "Customer not found")
        return {"message": "Customer updated"}

@app.delete("/customers/{customer_id}")
def delete_customer(customer_id: int):
    with connect() as db:
        cur = db.execute("DELETE FROM customers WHERE id=?", (customer_id,))
        if not cur.rowcount:
            raise HTTPException(404, "Customer not found")
        return {"message": "Customer deleted"}

@app.get("/invoices")
def get_invoices():
    with connect() as db:
        rows = db.execute("""
        SELECT invoices.*, customers.phone AS customer_phone
        FROM invoices
        LEFT JOIN customers ON invoices.customer_id=customers.id
        ORDER BY invoices.id DESC
        """).fetchall()
        return [dict(r) for r in rows]

@app.post("/invoices")
def add_invoice(i: Invoice):
    if i.amount <= 0:
        raise HTTPException(400, "Invalid amount")
    with connect() as db:
        cur = db.execute("""
        INSERT INTO invoices(customer,amount,due_date,description,customer_id,promised_date)
        VALUES(?,?,?,?,?,?)
        """, (i.customer, i.amount, i.due_date, i.description,
              i.customer_id, i.promised_date))
        return {"id": cur.lastrowid, "message": "Invoice added"}

@app.put("/invoices/{invoice_id}")
def edit_invoice(invoice_id: int, i: Invoice):
    if i.amount <= 0:
        raise HTTPException(400, "Invalid amount")
    with connect() as db:
        row = db.execute(
            "SELECT paid FROM invoices WHERE id=?", (invoice_id,)
        ).fetchone()
        if row is None:
            raise HTTPException(404, "Invoice not found")
        if i.amount < row["paid"]:
            raise HTTPException(400, "Amount cannot be less than paid amount")
        db.execute("""
        UPDATE invoices SET customer=?,amount=?,due_date=?,description=?,
        customer_id=?,promised_date=? WHERE id=?
        """, (i.customer, i.amount, i.due_date, i.description,
              i.customer_id, i.promised_date, invoice_id))
        return {"message": "Invoice updated"}

@app.post("/invoices/{invoice_id}/payments")
def add_payment(invoice_id: int, p: Payment):
    if p.amount <= 0:
        raise HTTPException(400, "Invalid payment amount")
    with connect() as db:
        row = db.execute(
            "SELECT amount,paid FROM invoices WHERE id=?", (invoice_id,)
        ).fetchone()
        if row is None:
            raise HTTPException(404, "Invoice not found")
        if p.amount > row["amount"] - row["paid"]:
            raise HTTPException(400, "Payment exceeds remaining balance")
        db.execute(
            "UPDATE invoices SET paid=paid+? WHERE id=?",
            (p.amount, invoice_id)
        )
        db.execute(
            "INSERT INTO payments(invoice_id,amount) VALUES(?,?)",
            (invoice_id, p.amount)
        )
        return {"message": "Payment registered"}

@app.get("/invoices/{invoice_id}/payments")
def payment_history(invoice_id: int):
    with connect() as db:
        row = db.execute(
            "SELECT id FROM invoices WHERE id=?", (invoice_id,)
        ).fetchone()
        if row is None:
            raise HTTPException(404, "Invoice not found")
        return [dict(r) for r in db.execute(
            "SELECT * FROM payments WHERE invoice_id=? ORDER BY id DESC",
            (invoice_id,)
        ).fetchall()]

@app.delete("/invoices/{invoice_id}")
def delete_invoice(invoice_id: int):
    with connect() as db:
        cur = db.execute("DELETE FROM invoices WHERE id=?", (invoice_id,))
        if not cur.rowcount:
            raise HTTPException(404, "Invoice not found")
        db.execute("DELETE FROM payments WHERE invoice_id=?", (invoice_id,))
        return {"message": "Invoice deleted"}

@app.get("/summary")
def summary():
    with connect() as db:
        r = db.execute("""
        SELECT COUNT(*) AS count,
        COALESCE(SUM(amount),0) AS total,
        COALESCE(SUM(paid),0) AS paid
        FROM invoices
        """).fetchone()
        customers = db.execute("SELECT COUNT(*) FROM customers").fetchone()[0]
        return {
            "invoice_count": r["count"],
            "customer_count": customers,
            "total_receivables": r["total"],
            "total_paid": r["paid"],
            "remaining": r["total"] - r["paid"]
        }

@app.get("/report.csv")
def report_csv():
    with connect() as db:
        rows = db.execute("""
        SELECT customer,amount,paid,(amount-paid) AS remaining,due_date
        FROM invoices ORDER BY id DESC
        """).fetchall()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Customer", "Amount", "Paid", "Remaining", "Due date"])
    for r in rows:
        writer.writerow(list(r))

    data = "\ufeff" + output.getvalue()
    return StreamingResponse(
        iter([data]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=vosoolyar-report.csv"}
    )
