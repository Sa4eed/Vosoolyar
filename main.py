
from fastapi import FastAPI
from pydantic import BaseModel
from datetime import date

app = FastAPI(
    title="VosoolYar API",
    description="Receivables Management Web Service",
    version="1.0.0"
)

invoices = []

class Invoice(BaseModel):
    customer: str
    amount: float
    due_date: date

@app.get("/")
def home():
    return {
        "message": "Welcome to VosoolYar API",
        "status": "active"
    }

@app.get("/invoices")
def get_invoices():
    return invoices

@app.post("/invoices")
def add_invoice(invoice: Invoice):
    data = invoice.model_dump()
    data["id"] = len(invoices) + 1
    data["paid"] = 0
    invoices.append(data)
    return {
        "message": "Invoice created successfully",
        "invoice": data
    }

@app.get("/summary")
def summary():
    total = sum(i["amount"] for i in invoices)
    paid = sum(i["paid"] for i in invoices)
    return {
        "total_receivables": total,
        "paid": paid,
        "remaining": total - paid,
        "invoice_count": len(invoices)
    }
