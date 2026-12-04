import os, sqlite3, hashlib, hmac, secrets, time, csv, io, shutil
from datetime import datetime, date
from typing import Optional
from fastapi import FastAPI, HTTPException, Depends, Header, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, FileResponse
from pydantic import BaseModel, Field

DB = os.getenv("DB_PATH", "vosoolyar.db")
SECRET = os.getenv("APP_SECRET", "change-this-secret-before-production")
TOKEN_TTL = 43200

def now():
    return datetime.now().isoformat(timespec="seconds")

def conn():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    return c

def pw_hash(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 180000).hex()

def init_db():
    with conn() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS users(
            id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL, salt TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'employee', created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS customers(
            id INTEGER PRIMARY KEY, name TEXT NOT NULL,
            phone TEXT DEFAULT '', business TEXT DEFAULT '',
            notes TEXT DEFAULT '', created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS invoices(
            id INTEGER PRIMARY KEY, customer_id INTEGER,
            customer TEXT NOT NULL, amount REAL NOT NULL,
            paid REAL NOT NULL DEFAULT 0, due_date TEXT NOT NULL,
            description TEXT DEFAULT '', promised_date TEXT DEFAULT '',
            status TEXT DEFAULT 'open', created_at TEXT DEFAULT '',
            updated_at TEXT DEFAULT '',
            FOREIGN KEY(customer_id) REFERENCES customers(id) ON DELETE SET NULL
        );
        CREATE TABLE IF NOT EXISTS payments(
            id INTEGER PRIMARY KEY, invoice_id INTEGER NOT NULL,
            amount REAL NOT NULL, note TEXT DEFAULT '',
            paid_at TEXT NOT NULL, user_id INTEGER,
            FOREIGN KEY(invoice_id) REFERENCES invoices(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS activity(
            id INTEGER PRIMARY KEY, user_id INTEGER,
            action TEXT NOT NULL, detail TEXT DEFAULT '',
            created_at TEXT NOT NULL
        );
        """)
        cols = {r[1] for r in c.execute("PRAGMA table_info(invoices)")}
        migrations = {
            "customer_id": "INTEGER",
            "promised_date": "TEXT DEFAULT ''",
            "status": "TEXT DEFAULT 'open'",
            "created_at": "TEXT DEFAULT ''",
            "updated_at": "TEXT DEFAULT ''"
        }
        for name, definition in migrations.items():
            if name not in cols:
                c.execute(f"ALTER TABLE invoices ADD COLUMN {name} {definition}")
        c.execute("UPDATE invoices SET created_at=? WHERE created_at IS NULL OR created_at=''", (now(),))
        c.execute("UPDATE invoices SET updated_at=? WHERE updated_at IS NULL OR updated_at=''", (now(),))

init_db()

app = FastAPI(title="VosoolYar API", version="2.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"]
)

def token_for(user):
    payload = f"{user['id']}|{user['username']}|{user['role']}|{int(time.time())+TOKEN_TTL}"
    sig = hmac.new(SECRET.encode(), payload.encode(), hashlib.sha256).hexdigest()
    return secrets.token_urlsafe(8) + "." + payload.encode().hex() + "." + sig

def current_user(authorization: Optional[str] = Header(None)):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "ابتدا وارد حساب شوید")
    try:
        nonce, payload_hex, sig = authorization[7:].split(".")
        payload = bytes.fromhex(payload_hex).decode()
        expected = hmac.new(SECRET.encode(), payload.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            raise ValueError()
        uid, username, role, expiry = payload.split("|")
        if int(expiry) < int(time.time()):
            raise ValueError()
        with conn() as c:
            row = c.execute(
                "SELECT id,username,role FROM users WHERE id=?", (int(uid),)
            ).fetchone()
        if not row:
            raise ValueError()
        return dict(row)
    except Exception:
        raise HTTPException(401, "نشست نامعتبر یا منقضی شده است")

def admin(user=Depends(current_user)):
    if user["role"] != "admin":
        raise HTTPException(403, "این عملیات فقط برای مدیر مجاز است")
    return user

def log(user, action, detail=""):
    with conn() as c:
        c.execute(
            "INSERT INTO activity(user_id,action,detail,created_at) VALUES(?,?,?,?)",
            (user["id"], action, detail, now())
        )

class SetupIn(BaseModel):
    username: str = Field(min_length=3, max_length=40)
    password: str = Field(min_length=8, max_length=100)

class LoginIn(BaseModel):
    username: str
    password: str

class CustomerIn(BaseModel):
    name: str
    phone: str = ""
    business: str = ""
    notes: str = ""

class InvoiceIn(BaseModel):
    customer: str
    customer_id: Optional[int] = None
    amount: float = Field(gt=0)
    due_date: str
    promised_date: str = ""
    description: str = ""

class PaymentIn(BaseModel):
    amount: float = Field(gt=0)
    note: str = ""

@app.get("/")
def root():
    return {"service": "VosoolYar API", "status": "online", "docs": "/docs"}

@app.get("/health")
def health():
    return {"ok": True}

@app.get("/setup/status")
def setup_status():
    with conn() as c:
        n = c.execute("SELECT COUNT(*) n FROM users").fetchone()["n"]
    return {"needs_setup": n == 0}

@app.post("/setup")
def setup(data: SetupIn):
    with conn() as c:
        if c.execute("SELECT COUNT(*) n FROM users").fetchone()["n"] > 0:
            raise HTTPException(403, "حساب مدیر قبلاً ساخته شده است")
        salt = secrets.token_hex(16)
        c.execute(
            "INSERT INTO users(username,password_hash,salt,role,created_at) VALUES(?,?,?,?,?)",
            (data.username, pw_hash(data.password, salt), salt, "admin", now())
        )
    return {"ok": True, "message": "حساب مدیر ساخته شد"}

@app.post("/login")
def login(data: LoginIn):
    with conn() as c:
        u = c.execute("SELECT * FROM users WHERE username=?", (data.username,)).fetchone()
    if not u or not hmac.compare_digest(pw_hash(data.password, u["salt"]), u["password_hash"]):
        raise HTTPException(401, "نام کاربری یا رمز عبور اشتباه است")
    user = {"id": u["id"], "username": u["username"], "role": u["role"]}
    return {"token": token_for(user), "user": user}

@app.get("/me")
def me(user=Depends(current_user)):
    return user

@app.post("/users")
def add_user(data: SetupIn, role: str = "employee", user=Depends(admin)):
    if role not in ("admin", "employee"):
        raise HTTPException(400, "نقش نامعتبر است")
    salt = secrets.token_hex(16)
    try:
        with conn() as c:
            c.execute(
                "INSERT INTO users(username,password_hash,salt,role,created_at) VALUES(?,?,?,?,?)",
                (data.username, pw_hash(data.password, salt), salt, role, now())
            )
    except sqlite3.IntegrityError:
        raise HTTPException(409, "این نام کاربری قبلاً ثبت شده است")
    log(user, "ایجاد کاربر", data.username)
    return {"ok": True}

@app.get("/users")
def users(user=Depends(admin)):
    with conn() as c:
        return [dict(x) for x in c.execute(
            "SELECT id,username,role,created_at FROM users ORDER BY id"
        )]

@app.get("/customers")
def customers(user=Depends(current_user)):
    with conn() as c:
        return [dict(x) for x in c.execute("SELECT * FROM customers ORDER BY id DESC")]

@app.post("/customers")
def add_customer(data: CustomerIn, user=Depends(current_user)):
    with conn() as c:
        cur = c.execute(
            "INSERT INTO customers(name,phone,business,notes,created_at) VALUES(?,?,?,?,?)",
            (data.name, data.phone, data.business, data.notes, now())
        )
        cid = cur.lastrowid
    log(user, "ثبت مشتری", data.name)
    return {"id": cid, "ok": True}

@app.put("/customers/{cid}")
def edit_customer(cid: int, data: CustomerIn, user=Depends(current_user)):
    with conn() as c:
        cur = c.execute(
            "UPDATE customers SET name=?,phone=?,business=?,notes=? WHERE id=?",
            (data.name, data.phone, data.business, data.notes, cid)
        )
        if cur.rowcount == 0:
            raise HTTPException(404, "مشتری پیدا نشد")
        c.execute("UPDATE invoices SET customer=? WHERE customer_id=?", (data.name, cid))
    log(user, "ویرایش مشتری", data.name)
    return {"ok": True}

@app.delete("/customers/{cid}")
def del_customer(cid: int, user=Depends(admin)):
    with conn() as c:
        c.execute("DELETE FROM customers WHERE id=?", (cid,))
    log(user, "حذف مشتری", str(cid))
    return {"ok": True}

@app.get("/invoices")
def invoices(user=Depends(current_user)):
    with conn() as c:
        return [dict(x) for x in c.execute("""
            SELECT i.*, COALESCE(c.phone,'') phone
            FROM invoices i LEFT JOIN customers c ON c.id=i.customer_id
            ORDER BY i.id DESC
        """)]

@app.post("/invoices")
def add_invoice(data: InvoiceIn, user=Depends(current_user)):
    with conn() as c:
        cur = c.execute("""
            INSERT INTO invoices(customer_id,customer,amount,paid,due_date,
            promised_date,description,status,created_at,updated_at)
            VALUES(?,?,?,?,?,?,?,?,?,?)
        """, (
            data.customer_id, data.customer, data.amount, 0, data.due_date,
            data.promised_date, data.description, "open", now(), now()
        ))
        iid = cur.lastrowid
    log(user, "ثبت فاکتور", f"#{iid} {data.customer}")
    return {"id": iid, "ok": True}

@app.put("/invoices/{iid}")
def edit_invoice(iid: int, data: InvoiceIn, user=Depends(current_user)):
    with conn() as c:
        row = c.execute("SELECT paid FROM invoices WHERE id=?", (iid,)).fetchone()
        if not row:
            raise HTTPException(404, "فاکتور پیدا نشد")
        if data.amount < row["paid"]:
            raise HTTPException(400, "مبلغ فاکتور نمی‌تواند از پرداختی کمتر باشد")
        c.execute("""
            UPDATE invoices SET customer_id=?,customer=?,amount=?,due_date=?,
            promised_date=?,description=?,status=?,updated_at=? WHERE id=?
        """, (
            data.customer_id, data.customer, data.amount, data.due_date,
            data.promised_date, data.description,
            "paid" if data.amount == row["paid"] else "open", now(), iid
        ))
    log(user, "ویرایش فاکتور", f"#{iid}")
    return {"ok": True}

@app.post("/invoices/{iid}/payments")
def payment(iid: int, data: PaymentIn, user=Depends(current_user)):
    with conn() as c:
        row = c.execute("SELECT amount,paid FROM invoices WHERE id=?", (iid,)).fetchone()
        if not row:
            raise HTTPException(404, "فاکتور پیدا نشد")
        if data.amount > row["amount"] - row["paid"] + 0.001:
            raise HTTPException(400, "مبلغ پرداخت بیشتر از مانده بدهی است")
        c.execute(
            "INSERT INTO payments(invoice_id,amount,note,paid_at,user_id) VALUES(?,?,?,?,?)",
            (iid, data.amount, data.note, now(), user["id"])
        )
        paid = row["paid"] + data.amount
        c.execute(
            "UPDATE invoices SET paid=?,status=?,updated_at=? WHERE id=?",
            (paid, "paid" if paid >= row["amount"] else "open", now(), iid)
        )
    log(user, "ثبت دریافت", f"فاکتور #{iid} مبلغ {data.amount}")
    return {"ok": True, "paid": paid, "remaining": row["amount"] - paid}

@app.get("/invoices/{iid}/payments")
def payment_history(iid: int, user=Depends(current_user)):
    with conn() as c:
        return [dict(x) for x in c.execute("""
            SELECT p.*,u.username FROM payments p
            LEFT JOIN users u ON u.id=p.user_id
            WHERE invoice_id=? ORDER BY p.id DESC
        """, (iid,))]

@app.delete("/invoices/{iid}")
def del_invoice(iid: int, user=Depends(admin)):
    with conn() as c:
        c.execute("DELETE FROM invoices WHERE id=?", (iid,))
    log(user, "حذف فاکتور", str(iid))
    return {"ok": True}

@app.get("/summary")
def summary(user=Depends(current_user)):
    with conn() as c:
        r = c.execute("""
            SELECT COALESCE(SUM(amount),0) total_amount,
            COALESCE(SUM(paid),0) total_paid,COUNT(*) invoice_count
            FROM invoices
        """).fetchone()
        n = c.execute("SELECT COUNT(*) n FROM customers").fetchone()["n"]
    total, paid = float(r["total_amount"]), float(r["total_paid"])
    return {
        "total_amount": total, "total_paid": paid,
        "remaining": total-paid, "invoice_count": r["invoice_count"],
        "customer_count": n,
        "collection_rate": round(paid/total*100 if total else 0, 1)
    }

@app.get("/alerts")
def alerts(user=Depends(current_user)):
    today = date.today()
    with conn() as c:
        rows = [dict(x) for x in c.execute(
            "SELECT * FROM invoices WHERE amount>paid ORDER BY due_date"
        )]
    out = []
    for x in rows:
        try:
            d = date.fromisoformat(x["due_date"])
        except Exception:
            continue
        days = (d-today).days
        if days < 0:
            kind, label = "معوق", f"{abs(days)} روز از سررسید گذشته"
        elif days <= 7:
            kind, label = "نزدیک سررسید", f"{days} روز تا سررسید"
        else:
            continue
        out.append({
            "id": x["id"], "customer": x["customer"],
            "remaining": x["amount"]-x["paid"],
            "due_date": x["due_date"], "kind": kind, "label": label
        })
    return out

@app.get("/forecast")
def forecast(user=Depends(current_user)):
    with conn() as c:
        rows = [dict(x) for x in c.execute(
            "SELECT due_date,amount-paid remaining FROM invoices WHERE amount>paid"
        )]
    buckets = {}
    for x in rows:
        key = x["due_date"][:7]
        buckets[key] = buckets.get(key, 0) + x["remaining"]
    return [{"month": k, "expected": round(v, 2)} for k, v in sorted(buckets.items())]

@app.get("/activity")
def activity(user=Depends(admin)):
    with conn() as c:
        return [dict(x) for x in c.execute("""
            SELECT a.*,u.username FROM activity a
            LEFT JOIN users u ON u.id=a.user_id
            ORDER BY a.id DESC LIMIT 300
        """)]

@app.get("/report.csv")
def report(user=Depends(current_user)):
    with conn() as c:
        rows = c.execute("""
            SELECT id,customer,amount,paid,amount-paid remaining,
            due_date,promised_date,description FROM invoices ORDER BY id DESC
        """).fetchall()
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["شناسه","مشتری","مبلغ","پرداخت‌شده","مانده","سررسید","وعده پرداخت","توضیحات"])
    for r in rows:
        w.writerow(list(r))
    data = "\ufeff" + buf.getvalue()
    return StreamingResponse(
        iter([data.encode("utf-8")]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=vosoolyar-report.csv"}
    )

@app.get("/backup")
def backup(user=Depends(admin)):
    return FileResponse(DB, filename="vosoolyar-backup.db", media_type="application/octet-stream")

@app.post("/restore")
async def restore(file: UploadFile = File(...), user=Depends(admin)):
    if not file.filename.endswith((".db", ".sqlite", ".sqlite3")):
        raise HTTPException(400, "فقط فایل پشتیبان دیتابیس پذیرفته می‌شود")
    content = await file.read()
    if len(content) > 30*1024*1024:
        raise HTTPException(413, "حجم فایل بیشتر از ۳۰ مگابایت است")
    temp = DB + ".restore"
    with open(temp, "wb") as f:
        f.write(content)
    try:
        test = sqlite3.connect(temp)
        result = test.execute("PRAGMA integrity_check").fetchone()[0]
        test.close()
        if result != "ok":
            raise ValueError()
        shutil.copyfile(temp, DB)
        os.remove(temp)
    except Exception:
        if os.path.exists(temp):
            os.remove(temp)
        raise HTTPException(400, "فایل پشتیبان معتبر نیست")
    log(user, "بازیابی پشتیبان", file.filename)
    return {"ok": True, "message": "بازیابی انجام شد"}
