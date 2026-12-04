

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from datetime import date
import sqlite3

app = FastAPI(title="VosoolYar API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

def connect():
    conn = sqlite3.connect("vosoolyar.db")
    conn.row_factory = sqlite3.Row
    return conn

def setup():
    with connect() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS invoices (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                customer TEXT NOT NULL,
                amount REAL NOT NULL,
                paid REAL DEFAULT 0,
                due_date TEXT,
                description TEXT
            )
        """)

setup()

class Invoice(BaseModel):
    customer: str
    amount: float
    due_date: str
    description: str = ""

class Payment(BaseModel):
    amount: float

@app.get("/")
def home():
    return {
        "message": "VosoolYar API is running",
        "docs": "/docs"
    }

@app.get("/invoices")
def get_invoices():
    with connect() as db:
        rows = db.execute(
            "SELECT * FROM invoices ORDER BY id DESC"
        ).fetchall()
        return [dict(row) for row in rows]

@app.post("/invoices")
def add_invoice(invoice: Invoice):
    with connect() as db:
        cursor = db.execute(
            """INSERT INTO invoices
            (customer, amount, due_date, description)
            VALUES (?, ?, ?, ?)""",
            (
                invoice.customer,
                invoice.amount,
                invoice.due_date,
                invoice.description
            )
        )
        return {"id": cursor.lastrowid, "message": "Invoice added"}

@app.post("/invoices/{invoice_id}/payments")
def add_payment(invoice_id: int, payment: Payment):
    with connect() as db:
        row = db.execute(
            "SELECT * FROM invoices WHERE id = ?",
            (invoice_id,)
        ).fetchone()

        if row is None:
            raise HTTPException(404, "Invoice not found")

        if payment.amount <= 0:
            raise HTTPException(400, "Invalid payment amount")

        if payment.amount > row["amount"] - row["paid"]:
            raise HTTPException(400, "Payment exceeds remaining balance")

        db.execute(
            "UPDATE invoices SET paid = paid + ? WHERE id = ?",
            (payment.amount, invoice_id)
        )
        return {"message": "Payment registered"}

@app.delete("/invoices/{invoice_id}")
def delete_invoice(invoice_id: int):
    with connect() as db:
        cursor = db.execute(
            "DELETE FROM invoices WHERE id = ?",
            (invoice_id,)
        )
        if cursor.rowcount == 0:
            raise HTTPException(404, "Invoice not found")
        return {"message": "Invoice deleted"}

@app.get("/summary")
def summary():
    with connect() as db:
        row = db.execute("""
            SELECT
                COUNT(*) AS count,
                COALESCE(SUM(amount), 0) AS total,
                COALESCE(SUM(paid), 0) AS paid
            FROM invoices
        """).fetchone()

        return {
            "invoice_count": row["count"],
            "total_receivables": row["total"],
            "total_paid": row["paid"],
            "remaining": row["total"] - row["paid"]
        }
