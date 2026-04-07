from django.db import models

class Product(models.Model):
    name = models.CharField(max_length=255)
    category = models.CharField(max_length=255, null=True, blank=True)

    def __str__(self):
        return self.name

class SalesRecord(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE)
    sales_amount = models.DecimalField(max_digits=12, decimal_places=2)
    quantity_sold = models.IntegerField()
    date = models.DateField()
    revenue = models.DecimalField(max_digits=12, decimal_places=2)

    def __str__(self):
        return f"{self.product.name} - {self.date}"

