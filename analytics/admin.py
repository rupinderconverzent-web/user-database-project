from django.contrib import admin
from .models import Product, SalesRecord


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ['name', 'category']
    search_fields = ['name', 'category']
    list_filter = ['category']


@admin.register(SalesRecord)
class SalesRecordAdmin(admin.ModelAdmin):
    list_display = ['product', 'date', 'sales_amount', 'quantity_sold', 'revenue']
    list_filter = ['date', 'product__category']
    search_fields = ['product__name']
    date_hierarchy = 'date'
    ordering = ['-date']
