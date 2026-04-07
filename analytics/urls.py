from django.urls import path
from . import views

urlpatterns = [
    # Auth
    path('login/',  views.login_view,  name='login'),
    path('logout/', views.logout_view, name='logout'),

    # Dashboard (main page)
    path('', views.dashboard, name='dashboard'),

    # API endpoints
    path('api/stats/',        views.api_stats,       name='api_stats'),
    path('api/monthly/',      views.api_monthly,     name='api_monthly'),
    path('api/daily/',        views.api_daily,       name='api_daily'),
    path('api/categories/',   views.api_categories,  name='api_categories'),
    path('api/top-products/', views.api_top_products,name='api_top_products'),
    path('api/records/',      views.api_records,     name='api_records'),
    path('api/quantity-monthly/', views.api_quantity_monthly, name='api_quantity_monthly'),
    path('api/category-quantity/', views.api_category_quantity, name='api_category_quantity'),
    path('api/sales-size/', views.api_sales_size, name='api_sales_size'),
    path('api/revenue-distribution/', views.api_revenue_distribution, name='api_revenue_distribution'),
    
    # File upload
    path('upload/', views.upload_file, name='upload_file'),

    # CRUD on individual records
    path('record/add/',      views.add_record,     name='add_record'),
    path('record/<int:pk>/', views.record_detail,  name='record_detail'),

    # Export
    path('export/csv/',   views.export_csv,   name='export_csv'),
    path('export/excel/', views.export_excel, name='export_excel'),
]
