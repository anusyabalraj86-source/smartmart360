import random
from datetime import timedelta
from decimal import Decimal as D
from django.core.management.base import BaseCommand
from django.contrib.auth.models import User
from django.utils import timezone
from store.models import *

class Command(BaseCommand):
    def handle(self, *a, **k):
        if not User.objects.filter(username="staff").exists(): User.objects.create_user("staff", password="demo12345")
        if Product.objects.filter(is_demo=True).exists(): return
        now = timezone.localtime()
        rows = [("P001","Rice 5kg","Grocery",320,270,100,65),("P002","Cooking Oil 1L","Grocery",150,128,80,50),("P003","Sugar 1kg","Grocery",48,41,60,52),("P004","Milk 500ml","Dairy",30,26,90,90),("P005","Bath Soap","Personal care",40,31,120,12),("P006","Biscuits","Snacks",20,16,200,140)]
        for code,name,cat,price,cost,bought,sold in rows:
            p = Product.objects.create(code=code,name=name,category=cat,price=price,cost=cost,is_demo=True,expiry=now.date()+timedelta(10 if cat=="Dairy" or code=="P006" else 200))
            Move.objects.create(product=p,kind="IN",qty=bought,at=now-timedelta(31),is_demo=True,note="Opening purchase")
            left, i = sold, 0
            while left:
                n = min(left, max(1, sold//10)); left -= n; i += 1
                at = now - timedelta(days=i % 14, minutes=i)
                b = Bill.objects.create(is_demo=True,at=at,paid=True,method="Cash",staff="demo",subtotal=p.price*n if isinstance(p.price,D) else D(price*n))
                b.tax = D(price*n*5)/100; b.total = b.subtotal+b.tax; b.save()
                Item.objects.create(bill=b,product=p,qty=n,price=price,cost=cost)
                Move.objects.create(product=p,kind="OUT",qty=-n,at=at,is_demo=True,note=f"Bill {b.id}")
        for day in range(35):
            for h in range(9,22):
                at = (now-timedelta(day)).replace(hour=h,minute=0,second=0)
                if at <= now: Visit.objects.create(at=at,is_demo=True,count=random.randint(8,25)+(15 if h in (18,19) else 0))
