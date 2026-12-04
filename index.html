
<!DOCTYPE html>
<html lang="fa" dir="rtl">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>وصول‌یار | مدیریت مطالبات</title>
<style>
*{box-sizing:border-box}
body{margin:0;background:#f1f5f9;color:#172554;font-family:Tahoma,Arial}
header{background:#123c78;color:white;padding:22px 6%;display:flex;justify-content:space-between;align-items:center}
header h1{margin:0;font-size:25px}
header small{color:#bfdbfe}
main{max-width:1100px;margin:30px auto;padding:0 18px}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:15px}
.card,.panel{background:white;border-radius:14px;padding:22px;box-shadow:0 3px 15px #00000008;margin-bottom:18px}
.card p{color:#64748b;font-size:13px}
.card strong{font-size:23px;color:#1d4ed8}
input{width:100%;padding:13px;margin:7px 0;border:1px solid #cbd5e1;border-radius:8px;font-family:inherit}
button{background:#1d4ed8;color:white;border:0;padding:12px 18px;border-radius:8px;cursor:pointer;font-family:inherit;margin:4px}
button.danger{background:#dc2626}
button.green{background:#15803d}
table{width:100%;border-collapse:collapse;min-width:600px}
th,td{text-align:right;padding:13px;border-bottom:1px solid #e2e8f0;font-size:13px}
th{color:#64748b}
.table-wrap{overflow-x:auto}
#message{padding:10px;color:#166534}
footer{text-align:center;padding:25px;color:#64748b;font-size:12px}
</style>
</head>
<body>
<header>
<div><h1>وصول‌یار</h1><small>دستیار مدیریت و وصول مطالبات</small></div>
<span>پنل مدیریت کسب‌وکار</span>
</header>
<main>
<h2>داشبورد مدیریتی</h2>
<p>گزارش زنده وضعیت مطالبات</p>
<section class="cards">
<div class="card"><p>کل مطالبات</p><strong id="total">۰</strong></div>
<div class="card"><p>وصول‌شده</p><strong id="paid">۰</strong></div>
<div class="card"><p>مانده بدهی</p><strong id="remaining">۰</strong></div>
<div class="card"><p>تعداد فاکتورها</p><strong id="count">۰</strong></div>
</section>

<section class="panel">
<h3>ثبت فاکتور جدید</h3>
<input id="customer" placeholder="نام مشتری">
<input id="amount" type="number" min="1" placeholder="مبلغ فاکتور به تومان">
<label>تاریخ سررسید</label>
<input id="due" type="date">
<button onclick="addInvoice()">ثبت فاکتور</button>
</section>

<section class="panel">
<h3>فهرست مطالبات</h3>
<div id="message"></div>
<div class="table-wrap">
<table>
<thead><tr><th>مشتری</th><th>مبلغ</th><th>پرداخت‌شده</th><th>مانده</th><th>سررسید</th><th>عملیات</th></tr></thead>
<tbody id="invoices"></tbody>
</table>
</div>
</section>
</main>
<footer>VosoolYar © 2026 | سامانه مدیریت مطالبات</footer>

<script>
const API="https://YOUR-RENDER-ADDRESS.onrender.com";

const money=n=>Number(n).toLocaleString("fa-IR")+" تومان";
async function request(path,options={}){
 const response=await fetch(API+path,{
  ...options,
  headers:{"Content-Type":"application/json",...(options.headers||{})}
 });
 const data=await response.json();
 if(!response.ok)throw new Error(data.detail||"خطا در ارتباط با سرور");
 return data;
}
function message(text){document.getElementById("message").textContent=text}
async function load(){
 try{
  const [s,items]=await Promise.all([
   request("/summary"),request("/invoices")
  ]);
  document.getElementById("total").textContent=money(s.total_receivables);
  document.getElementById("paid").textContent=money(s.paid);
  document.getElementById("remaining").textContent=money(s.remaining);
  document.getElementById("count").textContent=Number(s.invoice_count).toLocaleString("fa-IR");
  const tbody=document.getElementById("invoices");
  tbody.innerHTML="";
  items.forEach(i=>{
   const tr=document.createElement("tr");
   const values=[i.customer,money(i.amount),money(i.paid),money(i.amount-i.paid),i.due_date];
   values.forEach(v=>{
    const td=document.createElement("td");
    td.textContent=v;
    tr.appendChild(td);
   });
   const td=document.createElement("td");
   const pay=document.createElement("button");
   pay.className="green";
   pay.textContent="ثبت پرداخت";
   pay.onclick=()=>addPayment(i.id);
   const del=document.createElement("button");
   del.className="danger";
   del.textContent="حذف";
   del.onclick=()=>deleteInvoice(i.id);
   td.append(pay,del);
   tr.appendChild(td);
   tbody.appendChild(tr);
  });
  message("اطلاعات با موفقیت دریافت شد");
 }catch(e){message("ارتباط برقرار نشد: "+e.message)}
}
async function addInvoice(){
 const customer=document.getElementById("customer").value.trim();
 const amount=Number(document.getElementById("amount").value);
 const due_date=document.getElementById("due").value;
 if(!customer||amount<=0||!due_date){message("اطلاعات فاکتور را کامل وارد کن");return}
 try{
  await request("/invoices",{method:"POST",body:JSON.stringify({customer,amount,due_date})});
  document.getElementById("customer").value="";
  document.getElementById("amount").value="";
  document.getElementById("due").value="";
  message("فاکتور ثبت شد");
  await load();
 }catch(e){message(e.message)}
}
async function addPayment(id){
 const amount=Number(prompt("مبلغ پرداختی به تومان را وارد کن:"));
 if(!Number.isFinite(amount)||amount<=0)return;
 try{
  await request("/invoices/"+id+"/payments",{method:"POST",body:JSON.stringify({amount})});
  message("پرداخت ثبت شد");
  await load();
 }catch(e){message(e.message)}
}
async function deleteInvoice(id){
 if(!confirm("این فاکتور حذف شود؟"))return;
 try{
  await request("/invoices/"+id,{method:"DELETE"});
  message("فاکتور حذف شد");
  await load();
 }catch(e){message(e.message)}
}
load();
</script>
</body>
</html>
