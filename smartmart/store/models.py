from django.db import models as m
from django.utils import timezone

class Base(m.Model):
    is_demo = m.BooleanField(default=False)
    at = m.DateTimeField(default=timezone.now)
    class Meta: abstract = True

class Product(Base):
    code = m.CharField(max_length=30)  # product ID / barcode
    name = m.CharField(max_length=80)
    category = m.CharField(max_length=40)
    price = m.DecimalField(max_digits=9, decimal_places=2)
    cost = m.DecimalField(max_digits=9, decimal_places=2)
    gst = m.PositiveIntegerField(default=5)
    reorder_level = m.PositiveIntegerField(default=20)
    expiry = m.DateField(null=True, blank=True)
    class Meta: unique_together = ("code", "is_demo")

class Move(Base):
    product = m.ForeignKey(Product, m.CASCADE)
    kind = m.CharField(max_length=3)  # IN, OUT, ADJ
    qty = m.IntegerField()  # signed
    note = m.CharField(max_length=100, blank=True)

class Visit(Base):
    count = m.PositiveIntegerField()

class Bill(Base):
    paid = m.BooleanField(default=False)
    method = m.CharField(max_length=10, blank=True)
    staff = m.CharField(max_length=150)
    subtotal = m.DecimalField(max_digits=11, decimal_places=2, default=0)
    tax = m.DecimalField(max_digits=11, decimal_places=2, default=0)
    total = m.DecimalField(max_digits=11, decimal_places=2, default=0)

class Item(m.Model):
    bill = m.ForeignKey(Bill, m.CASCADE, related_name="items")
    product = m.ForeignKey(Product, m.PROTECT)
    qty = m.PositiveIntegerField()
    price = m.DecimalField(max_digits=9, decimal_places=2)
    cost = m.DecimalField(max_digits=9, decimal_places=2)

class Alert(Base):
    product = m.ForeignKey(Product, m.CASCADE)
    kind = m.CharField(max_length=20)
    message = m.CharField(max_length=150)
    resolved = m.BooleanField(default=False)
