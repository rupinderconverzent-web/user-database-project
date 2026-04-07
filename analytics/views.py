import json
import io
import csv as csv_module
from datetime import datetime, timedelta
from decimal import Decimal

from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import JsonResponse, HttpResponse
from django.views.decorators.http import require_http_methods
from django.views.decorators.csrf import csrf_exempt
from django.db.models import Sum, Count, Avg, Max, Min
from django.db.models.functions import TruncMonth, TruncDate

from .models import Product, SalesRecord
from .utils import process_csv, process_pdf


# ─────────────────────────────────────────────
# AUTH VIEWS
# ─────────────────────────────────────────────

def login_view(request):
    if request.user.is_authenticated:
        return redirect('dashboard')
    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        password = request.POST.get('password', '').strip()
        user = authenticate(request, username=username, password=password)
        if user:
            login(request, user)
            return redirect(request.GET.get('next', 'dashboard'))
        else:
            messages.error(request, 'Invalid username or password.')
    return render(request, 'analytics/login.html')


def logout_view(request):
    logout(request)
    return redirect('login')


# ─────────────────────────────────────────────
# DASHBOARD
# ─────────────────────────────────────────────

@login_required
def dashboard(request):
    return render(request, 'analytics/dashboard.html', {
        'user': request.user,
    })


# ─────────────────────────────────────────────
# API: STATS
# ─────────────────────────────────────────────

@login_required
def api_stats(request):
    """Return KPI summary cards."""
    records = SalesRecord.objects.all()
    total_revenue = records.aggregate(s=Sum('revenue'))['s'] or Decimal('0')
    total_sales   = records.aggregate(s=Sum('sales_amount'))['s'] or Decimal('0')
    total_qty     = records.aggregate(s=Sum('quantity_sold'))['s'] or 0
    total_products = Product.objects.count()

    # Month-over-month revenue change
    today = datetime.today().date()
    first_this = today.replace(day=1)
    first_last = (first_this - timedelta(days=1)).replace(day=1)

    rev_this = records.filter(date__gte=first_this).aggregate(s=Sum('revenue'))['s'] or Decimal('0')
    rev_last = records.filter(date__gte=first_last, date__lt=first_this).aggregate(s=Sum('revenue'))['s'] or Decimal('0')
    if rev_last > 0:
        revenue_change = round(float((rev_this - rev_last) / rev_last * 100), 1)
    else:
        revenue_change = 0.0

    return JsonResponse({
        'total_revenue': float(total_revenue),
        'total_sales':   float(total_sales),
        'total_quantity': total_qty,
        'total_products': total_products,
        'revenue_change': revenue_change,
    })


# ─────────────────────────────────────────────
# API: MONTHLY TRENDS
# ─────────────────────────────────────────────

@login_required
def api_monthly(request):
    """Revenue by month for line chart."""
    data = (
        SalesRecord.objects
        .annotate(month=TruncMonth('date'))
        .values('month')
        .annotate(revenue=Sum('revenue'), sales=Sum('sales_amount'), qty=Sum('quantity_sold'))
        .order_by('month')
    )
    result = []
    for row in data:
        result.append({
            'month': row['month'].strftime('%b %Y') if row['month'] else '',
            'revenue': float(row['revenue'] or 0),
            'sales':   float(row['sales'] or 0),
            'quantity': int(row['qty'] or 0),
        })
    return JsonResponse({'data': result})


# ─────────────────────────────────────────────
# API: DAILY TRENDS
# ─────────────────────────────────────────────

@login_required
def api_daily(request):
    """Revenue by day of week for bar chart."""
    from django.db.models.functions import ExtractWeekDay
    data = (
        SalesRecord.objects
        .annotate(weekday=ExtractWeekDay('date'))
        .values('weekday')
        .annotate(revenue=Sum('revenue'))
        .order_by('weekday')
    )
    
    # Map Django weekday (1=Sunday, 7=Saturday) to labels
    days = {1: 'Sun', 2: 'Mon', 3: 'Tue', 4: 'Wed', 5: 'Thu', 6: 'Fri', 7: 'Sat'}
    result = []
    
    # Pre-fill all days with 0
    day_map = {d: 0.0 for d in range(1, 8)}
    for row in data:
        if row['weekday']:
            day_map[row['weekday']] = float(row['revenue'] or 0)
            
    for wd in range(1, 8):
        result.append({
            'day': days[wd],
            'revenue': day_map[wd]
        })
        
    return JsonResponse({'data': result})


# ─────────────────────────────────────────────
# API: CATEGORY BREAKDOWN
# ─────────────────────────────────────────────

@login_required
def api_categories(request):
    """Revenue per product category for donut chart."""
    data = (
        SalesRecord.objects
        .values('product__category')
        .annotate(revenue=Sum('revenue'), count=Count('id'))
        .order_by('-revenue')
    )
    result = [
        {
            'category': row['product__category'] or 'General',
            'revenue': float(row['revenue'] or 0),
            'count': row['count'],
        }
        for row in data
    ]
    return JsonResponse({'data': result})


# ─────────────────────────────────────────────
# API: TOP PRODUCTS
# ─────────────────────────────────────────────

@login_required
def api_top_products(request):
    """Top 10 products by revenue."""
    data = (
        SalesRecord.objects
        .values('product__name', 'product__category')
        .annotate(
            revenue=Sum('revenue'),
            sales=Sum('sales_amount'),
            qty=Sum('quantity_sold'),
        )
        .order_by('-revenue')[:10]
    )
    result = [
        {
            'name': row['product__name'],
            'category': row['product__category'] or 'General',
            'revenue': float(row['revenue'] or 0),
            'sales':   float(row['sales'] or 0),
            'quantity': int(row['qty'] or 0),
        }
        for row in data
    ]
    return JsonResponse({'data': result})


# ─────────────────────────────────────────────
# API: ALL RECORDS (TABLE)
# ─────────────────────────────────────────────

@login_required
def api_records(request):
    """Paginated list of all SalesRecords."""
    page     = int(request.GET.get('page', 1))
    per_page = int(request.GET.get('per_page', 20))
    search   = request.GET.get('search', '').strip()

    qs = SalesRecord.objects.select_related('product').order_by('-date', '-id')
    if search:
        qs = qs.filter(product__name__icontains=search)

    total = qs.count()
    start = (page - 1) * per_page
    records = qs[start:start + per_page]

    data = [
        {
            'id':           r.id,
            'product_name': r.product.name,
            'category':     r.product.category or 'General',
            'sales_amount': float(r.sales_amount),
            'quantity_sold': r.quantity_sold,
            'date':         r.date.strftime('%Y-%m-%d'),
            'revenue':      float(r.revenue),
        }
        for r in records
    ]
    return JsonResponse({'data': data, 'total': total, 'page': page, 'per_page': per_page})


# ─────────────────────────────────────────────
# FILE UPLOAD
# ─────────────────────────────────────────────

@login_required
@require_http_methods(["POST"])
def upload_file(request):
    uploaded = request.FILES.get('file')
    if not uploaded:
        return JsonResponse({'success': False, 'error': 'No file uploaded.'}, status=400)

    name = uploaded.name.lower()
    try:
        if name.endswith('.csv'):
            count = process_csv(uploaded)
        elif name.endswith('.pdf'):
            count = process_pdf(uploaded)
        else:
            return JsonResponse({'success': False, 'error': 'Only CSV and PDF files are supported.'}, status=400)
        return JsonResponse({'success': True, 'message': f'{count} records imported successfully.'})
    except ValueError as ve:
        return JsonResponse({'success': False, 'error': str(ve)}, status=422)
    except Exception as e:
        return JsonResponse({'success': False, 'error': f'Unexpected error: {str(e)}'}, status=500)


# ─────────────────────────────────────────────
# CRUD: EDIT RECORD
# ─────────────────────────────────────────────

@login_required
def record_detail(request, pk):
    record = get_object_or_404(SalesRecord, pk=pk)
    if request.method == 'GET':
        return JsonResponse({
            'id':            record.id,
            'product_name':  record.product.name,
            'category':      record.product.category or '',
            'sales_amount':  float(record.sales_amount),
            'quantity_sold': record.quantity_sold,
            'date':          record.date.strftime('%Y-%m-%d'),
            'revenue':       float(record.revenue),
        })
    elif request.method == 'PUT':
        try:
            body = json.loads(request.body)
            product_name = str(body.get('product_name', record.product.name)).strip()
            category     = str(body.get('category', record.product.category or 'General')).strip()
            sales_amount = float(body.get('sales_amount', record.sales_amount))
            quantity_sold = int(body.get('quantity_sold', record.quantity_sold))
            date_str     = body.get('date', record.date.strftime('%Y-%m-%d'))
            revenue      = float(body.get('revenue', record.revenue))

            dt = datetime.strptime(date_str, '%Y-%m-%d').date()

            # Update product (get or create by new name)
            if product_name != record.product.name:
                product, _ = Product.objects.get_or_create(name=product_name, defaults={'category': category})
            else:
                product = record.product
            product.category = category
            product.save()

            record.product = product
            record.sales_amount = sales_amount
            record.quantity_sold = quantity_sold
            record.date = dt
            record.revenue = revenue
            record.save()

            return JsonResponse({'success': True, 'message': 'Record updated successfully.'})
        except Exception as e:
            return JsonResponse({'success': False, 'error': str(e)}, status=400)
    elif request.method == 'DELETE':
        record.delete()
        return JsonResponse({'success': True, 'message': 'Record deleted successfully.'})
    return JsonResponse({'error': 'Method not allowed.'}, status=405)


# ─────────────────────────────────────────────
# CRUD: ADD RECORD
# ─────────────────────────────────────────────

@login_required
@require_http_methods(["POST"])
def add_record(request):
    try:
        body = json.loads(request.body)
        product_name  = str(body['product_name']).strip()
        category      = str(body.get('category', 'General')).strip()
        sales_amount  = float(body['sales_amount'])
        quantity_sold = int(body['quantity_sold'])
        date_str      = body['date']
        revenue       = float(body['revenue'])

        dt = datetime.strptime(date_str, '%Y-%m-%d').date()
        product, _ = Product.objects.get_or_create(name=product_name, defaults={'category': category})
        product.category = category
        product.save()

        SalesRecord.objects.create(
            product=product,
            sales_amount=sales_amount,
            quantity_sold=quantity_sold,
            date=dt,
            revenue=revenue,
        )
        return JsonResponse({'success': True, 'message': 'Record added successfully.'})
    except KeyError as ke:
        return JsonResponse({'success': False, 'error': f'Missing field: {ke}'}, status=400)
    except Exception as e:
        return JsonResponse({'success': False, 'error': str(e)}, status=400)


# ─────────────────────────────────────────────
# EXPORT
# ─────────────────────────────────────────────

@login_required
def export_csv(request):
    """Download all records as a CSV file."""
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename="sales_data.csv"'

    writer = csv_module.writer(response)
    writer.writerow(['Product Name', 'Product Category', 'Sales Amount', 'Quantity Sold', 'Date', 'Revenue'])

    for r in SalesRecord.objects.select_related('product').order_by('-date'):
        writer.writerow([
            r.product.name,
            r.product.category or 'General',
            float(r.sales_amount),
            r.quantity_sold,
            r.date.strftime('%Y-%m-%d'),
            float(r.revenue),
        ])
    return response


@login_required
def export_excel(request):
    """Download all records as an Excel (.xlsx) file."""
    try:
        import openpyxl
        from openpyxl.styles import Font, PatternFill, Alignment
        from openpyxl.utils import get_column_letter

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Sales Data"

        headers = ['Product Name', 'Product Category', 'Sales Amount', 'Quantity Sold', 'Date', 'Revenue']
        header_font  = Font(bold=True, color="FFFFFF")
        header_fill  = PatternFill("solid", fgColor="6366F1")
        align_center = Alignment(horizontal="center")

        for col_idx, header in enumerate(headers, 1):
            cell = ws.cell(row=1, column=col_idx, value=header)
            cell.font  = header_font
            cell.fill  = header_fill
            cell.alignment = align_center
            ws.column_dimensions[get_column_letter(col_idx)].width = 20

        for r in SalesRecord.objects.select_related('product').order_by('-date'):
            ws.append([
                r.product.name,
                r.product.category or 'General',
                float(r.sales_amount),
                r.quantity_sold,
                r.date.strftime('%Y-%m-%d'),
                float(r.revenue),
            ])

        buf = io.BytesIO()
        wb.save(buf)
        buf.seek(0)

        response = HttpResponse(
            buf.read(),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        )
        response['Content-Disposition'] = 'attachment; filename="sales_data.xlsx"'
        return response
    except ImportError:
        return HttpResponse("openpyxl is not installed. Run: pip install openpyxl", status=500)


# ─────────────────────────────────────────────
# NEW API: EXTRA CHARTS
# ─────────────────────────────────────────────

@login_required
def api_quantity_monthly(request):
    data = SalesRecord.objects.annotate(month=TruncMonth('date')).values('month').annotate(qty=Sum('quantity_sold')).order_by('month')
    result = [{'month': row['month'].strftime('%b %Y') if row['month'] else '', 'quantity': int(row['qty'] or 0)} for row in data]
    return JsonResponse({'data': result})

@login_required
def api_category_quantity(request):
    data = SalesRecord.objects.values('product__category').annotate(qty=Sum('quantity_sold')).order_by('-qty')
    result = [{'category': row['product__category'] or 'General', 'quantity': int(row['qty'] or 0)} for row in data]
    return JsonResponse({'data': result})

@login_required
def api_sales_size(request):
    data = SalesRecord.objects.annotate(month=TruncMonth('date')).values('month').annotate(avg_sales=Avg('sales_amount')).order_by('month')
    result = [{'month': row['month'].strftime('%b %Y') if row['month'] else '', 'avg_sales': float(row['avg_sales'] or 0)} for row in data]
    return JsonResponse({'data': result})

@login_required
def api_revenue_distribution(request):
    large = SalesRecord.objects.filter(revenue__gte=1000).count()
    small = SalesRecord.objects.filter(revenue__lt=1000).count()
    return JsonResponse({'data': [{'label': '>= $1000', 'count': large}, {'label': '< $1000', 'count': small}]})

