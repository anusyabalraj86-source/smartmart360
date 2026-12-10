import math, json
from collections import defaultdict
from datetime import timedelta, date
from decimal import Decimal
from urllib.parse import urlencode
from django.conf import settings
from django.contrib.auth import views as auth
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Sum
from django.shortcuts import render, redirect, get_object_or_404
from django.urls import path
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_POST
from .models import *

def demo(r): return r.session.get("demo", True)
def local(d): return timezone.localtime(d)
def fmt(d): return local(d).strftime("%d-%m-%Y %I:%M %p")

def stock(p):
    t = {k: 0 for k in ("IN", "OUT", "ADJ")}
    for x in p.move_set.values("kind").annotate(s=Sum("qty")): t[x["kind"]] = x["s"]
    return t["IN"], -t["OUT"], sum(t.values())

def products(r):
    since = timezone.now() - timedelta(days=30)
    out = []
    for p in Product.objects.filter(is_demo=demo(r)).order_by("name"):
        p.bought, p.sold, p.left = stock(p)
        p.recent = -(p.move_set.filter(kind="OUT", at__gte=since).aggregate(s=Sum("qty"))["s"] or 0)
        p.reorder = max(0, math.ceil(p.recent / 30 * 14 + p.reorder_level - p.left)) if p.left <= p.reorder_level else 0
        p.status = "Out of stock" if p.left <= 0 else "Low stock" if p.left <= p.reorder_level else "In stock"
        out.append(p)
    return out

def filtered(r, qs):
    g = r.GET
    if parse_date(g.get("from", "")): qs = qs.filter(at__date__gte=g["from"])
    if parse_date(g.get("to", "")): qs = qs.filter(at__date__lte=g["to"])
    if g.get("t1"): qs = qs.filter(at__time__gte=g["t1"])
    if g.get("t2"): qs = qs.filter(at__time__lte=g["t2"])
    return qs.order_by("-at")

def page(r, title, stats=(), tables=(), **extra):
    q = r.GET.get("q", "").lower()
    if q: tables = [(t, h, [x for x in rows if q in " ".join(map(str, x)).lower()]) for t, h, rows in tables]
    return render(r, "page.html", dict(title=title, stats=stats, tables=tables, demo=demo(r), **extra))

def grouped(rows, key):
    d = defaultdict(int)
    for at, v in rows: d[key(local(at).date())] += v
    return list(d.items())

PERIODS = [("Daily", lambda d: d.strftime("%d-%m-%Y")), ("Weekly (week starting)", lambda d: (d - timedelta(d.weekday())).strftime("%d-%m-%Y")), ("Monthly", lambda d: d.strftime("%b %Y"))]

@login_required
def customers(r):
    if r.method == "POST":
        n = r.POST.get("count", "")
        if n.isdigit(): Visit.objects.create(count=int(n), is_demo=demo(r))
        return redirect(r.path)
    v = list(filtered(r, Visit.objects.filter(is_demo=demo(r))))
    today = [x for x in v if local(x.at).date() == timezone.localdate()]
    hours = defaultdict(int)
    for x in v: hours[local(x.at).hour] += x.count
    part = lambda a, b: sum(x.count for x in today if a <= local(x.at).hour < b)
    stats = [("Date", timezone.localdate().strftime("%d-%m-%Y")), ("Today's customers", sum(x.count for x in today)), ("Morning (before 12)", part(0, 12)), ("Afternoon (12-5)", part(12, 17)), ("Evening (after 5)", part(17, 24))]
    hour = lambda h: f"{h % 12 or 12:02d}:00 {'AM' if h < 12 else 'PM'}"
    tables = [("Entry log", ["Date", "Time", "Customers entered"], [(local(x.at).strftime("%d-%m-%Y"), local(x.at).strftime("%I:%M %p"), x.count) for x in v[:200]]),
        ("Hourly count (filtered period)", ["Hour", "Customers"], [(hour(h), n) for h, n in sorted(hours.items())]),
        ("Peak shopping hours", ["Hour", "Customers"], [(hour(h), n) for h, n in sorted(hours.items(), key=lambda x: -x[1])[:3]])]
    tables += [(f"{n} visitors", ["Period", "Customers"], grouped([(x.at, x.count) for x in v], k)) for n, k in PERIODS]
    return page(r, "Customer Counting", stats, tables, dates=True, visit_form=True)

@login_required
def prediction(r):
    ps = products(r)
    head = ["ID", "Product", "Category", "Purchased", "Sold", "Remaining", "Status", "Sold (30d)", "Reorder qty"]
    row = lambda p: (p.code, p.name, p.category, p.bought, p.sold, p.left, p.status, p.recent, p.reorder)
    rank = sorted(ps, key=lambda p: -p.recent)
    half = len(rank) // 2
    stats = [("Purchased", sum(p.bought for p in ps)), ("Sold", sum(p.sold for p in ps)), ("Remaining", sum(p.left for p in ps)), ("Low / out", sum(p.status != "In stock" for p in ps))]
    return page(r, "Stock Prediction", stats, [(t, head, [row(p) for p in x]) for t, x in [("All products", ps), ("Low stock", [p for p in ps if p.status != "In stock"]), ("Fast-moving", rank[:min(5, half)]), ("Slow-moving", rank[::-1][:min(5, len(rank) - half)])]], note="Reorder qty = 14 days of average sales (last 30 days) + reorder level - remaining.")

@login_required
def inventory(r):
    d, error = demo(r), ""
    if r.method == "POST":
        f = r.POST
        try:
            with transaction.atomic():
                if f["action"] == "product":
                    p = Product(is_demo=d, expiry=f["expiry"] or None, **{k: f[k].strip() for k in ("code", "name", "category", "price", "cost", "gst", "reorder_level")})
                    p.full_clean(); p.save()
                else:
                    p = Product.objects.get(code=f["code"].strip(), is_demo=d)
                    n, kind = int(f["qty"]), f["action"]
                    if kind not in ("IN", "ADJ") or (kind == "IN" and n <= 0) or stock(p)[2] + n < 0: raise ValueError("Invalid quantity")
                    Move.objects.create(product=p, kind=kind, qty=n, note=f["note"], is_demo=d)
            return redirect(r.path)
        except Exception as e: error = str(e)
    ps = products(r)
    moves = list(filtered(r, Move.objects.filter(is_demo=d).select_related("product")))
    tables = [("Current stock", ["ID", "Product", "Added", "Sold", "Remaining"], [(p.code, p.name, p.bought, p.sold, p.left) for p in ps])]
    tables += [(t, ["Date & time", "Product", "Qty", "Note"], [(fmt(x.at), x.product.name, x.qty, x.note) for x in moves if x.kind == k][:200]) for t, k in [("Stock-in history", "IN"), ("Stock-out history", "OUT"), ("Adjustments", "ADJ")]]
    return page(r, "Inventory", [("Total stock", sum(p.left for p in ps)), ("Added", sum(p.bought for p in ps)), ("Sold", sum(p.sold for p in ps))], tables, dates=True, stock_forms=True, error=error)

@login_required
def sales(r):
    d = demo(r)
    all_paid = Bill.objects.filter(is_demo=d, paid=True)
    bills = list(filtered(r, all_paid).prefetch_related("items__product"))
    best = defaultdict(int)
    for b in bills:
        for i in b.items.all(): best[i.product.name] += i.qty
    profit = sum((i.price - i.cost) * i.qty for b in bills for i in b.items.all())
    stats = [("Today's sales ₹", sum(b.total for b in all_paid.filter(at__date=timezone.localdate()))), ("Revenue ₹ (incl. GST)", sum(b.total for b in bills)), ("Gross profit ₹", profit), ("Bills", len(bills))]
    daily = defaultdict(Decimal)
    for b in bills: daily[local(b.at).date()] += b.total
    top = max(daily.values(), default=1)
    chart = [(k.strftime("%d-%m"), v, int(v / top * 100)) for k, v in sorted(daily.items())[-14:]]
    tables = [("Best sellers", ["Product", "Units"], sorted(best.items(), key=lambda x: -x[1])[:10])]
    tables += [(f"{n} sales", ["Period", "₹"], grouped([(b.at, b.total) for b in bills], k)) for n, k in PERIODS]
    tables.append(("Transactions", ["Bill", "Date & time", "Staff", "Method", "Total ₹"], [(b.id, fmt(b.at), b.staff, b.method, b.total) for b in bills[:200]]))
    return page(r, "Sales & Profit", stats, tables, dates=True, chart=chart)

def sync_alerts(r):
    for p in products(r):
        now = {}
        if p.left <= 0: now["Out of stock"] = f"{p.name} is out of stock"
        elif p.left <= p.reorder_level: now["Low stock"] = f"{p.name}: only {p.left} left"
        if p.reorder: now["Reorder"] = f"Reorder {p.reorder} of {p.name}"
        if p.expiry and p.left > 0 and p.expiry <= timezone.localdate() + timedelta(30): now["Expiry"] = f"{p.name} expiry date {p.expiry:%d-%m-%Y}"
        Alert.objects.filter(product=p, resolved=False).exclude(kind__in=now).update(resolved=True)
        for k, msg in now.items():
            # a manually resolved alert is not raised again the same day
            if not Alert.objects.filter(product=p, kind=k, resolved=True, at__date=timezone.localdate()).exists():
                Alert.objects.update_or_create(product=p, kind=k, resolved=False, defaults={"message": msg, "is_demo": p.is_demo})

@login_required
def alerts(r):
    if r.method == "POST":
        Alert.objects.filter(id=r.POST["id"], is_demo=demo(r)).update(resolved=True)
        return redirect(r.path)
    sync_alerts(r)
    a = list(filtered(r, Alert.objects.filter(is_demo=demo(r))))
    return page(r, "Alerts", [("Pending", sum(not x.resolved for x in a)), ("Resolved", sum(x.resolved for x in a))], dates=True, alerts=[x for x in a if r.GET.get("q", "").lower() in (x.kind + x.message).lower()])

@login_required
def billing(r):
    d, error = demo(r), ""
    if r.method == "POST":
        try:
            cart = json.loads(r.POST["cart"])
            if not cart: raise ValueError("Bill is empty")
            with transaction.atomic():
                b = Bill.objects.create(is_demo=d, staff=r.user.username)
                for code, n in cart.items():
                    p, n = Product.objects.get(code=code, is_demo=d), int(n)
                    if n < 1 or n > stock(p)[2]: raise ValueError(f"Not enough stock: {p.name}")
                    Item.objects.create(bill=b, product=p, qty=n, price=p.price, cost=p.cost)
                    b.subtotal += p.price * n
                    b.tax += (p.price * n * p.gst / 100).quantize(Decimal("0.01"))
                b.total = b.subtotal + b.tax
                b.save()
            return redirect("bill", b.id)
        except Exception as e: error = str(e)
    items = [{"code": p.code, "name": p.name, "price": float(p.price), "gst": p.gst, "left": p.left} for p in products(r)]
    return render(r, "billing.html", {"title": "Mobile Billing", "demo": d, "items": items, "error": error, "bills": Bill.objects.filter(is_demo=d).order_by("-at")[:30]})

@login_required
def bill(r, pk):
    b, error = get_object_or_404(Bill, pk=pk, is_demo=demo(r)), ""
    if r.method == "POST" and r.POST.get("method") in ("UPI", "Cash", "Card"):
        try:
            with transaction.atomic():
                # conditional update so a double click cannot deduct stock twice
                if Bill.objects.filter(pk=pk, paid=False).update(paid=True, method=r.POST["method"], at=timezone.now()):
                    for i in b.items.all():
                        if i.qty > stock(i.product)[2]: raise ValueError(f"Not enough stock: {i.product.name}")
                        Move.objects.create(product=i.product, kind="OUT", qty=-i.qty, note=f"Bill {b.id}", is_demo=b.is_demo)
            return redirect("bill", pk)
        except ValueError as e: error = str(e)
    pa = "demo@invalid" if b.is_demo else settings.UPI_ID
    upi = "upi://pay?" + urlencode({"pa": pa, "pn": "SMART MART 360", "am": b.total, "cu": "INR"}) if pa else ""
    return render(r, "bill.html", {"title": f"Bill {b.id}", "demo": b.is_demo, "b": b, "upi": upi, "error": error})

FEATURES = [("customers", "Smart Customer Counting", customers), ("prediction", "AI-Based Stock Prediction", prediction), ("billing", "Mobile-Based Smart Billing", billing), ("inventory", "Automatic Stock Management", inventory), ("sales", "Sales & Profit Analytics", sales), ("alerts", "Smart Alerts & Notifications", alerts)]

def home(r): return render(r, "home.html", {"features": FEATURES_NAV, "demo": demo(r)})
FEATURES_NAV = [(s, n) for s, n, _ in FEATURES]

@require_POST
def mode(r):
    r.session["demo"] = not demo(r)
    return redirect("home")

urlpatterns = [path("", home, name="home"), path("mode/", mode), path("login/", auth.LoginView.as_view(template_name="login.html", next_page="/")), path("logout/", auth.LogoutView.as_view(next_page="/")), path("billing/<int:pk>/", bill, name="bill")] + [path(f"{s}/", v) for s, _, v in FEATURES]
