import pandas as pd
import pdfplumber
import io
from dateutil import parser
from .models import Product, SalesRecord

def clean_amount(val):
    if pd.isna(val) or val == '':
        return 0.0
    if isinstance(val, str):
        val = val.replace('$', '').replace(',', '').strip()
    try:
        return float(val)
    except Exception:
        return 0.0

def process_dataframe(df):
    # Fuzzy map required columns
    column_mapping = {
        'Product Name': ['product name', 'item', 'product', 'name', 'item name'],
        'Product Category': ['product category', 'category', 'type', 'group'],
        'Sales Amount': ['sales amount', 'price', 'sales', 'amount', 'unit price'],
        'Quantity Sold': ['quantity sold', 'qty', 'quantity', 'count', 'units'],
        'Date': ['date', 'time', 'timestamp', 'created_at'],
        'Revenue': ['revenue', 'total', 'total amount', 'total price', 'net']
    }
    
    # Normalize current columns
    current_cols = df.columns.astype(str)
    current_cols_lower = current_cols.str.strip().str.lower()
    
    rename_dict = {}
    missing_cols = []
    
    for req, aliases in column_mapping.items():
        found = False
        for alias in aliases:
            if alias in current_cols_lower.values:
                # Find original column name
                idx = (current_cols_lower == alias).argmax()
                rename_dict[current_cols[idx]] = req
                found = True
                break
        if not found:
            # Fallback to checking substrings
            for col, col_lower in zip(current_cols, current_cols_lower):
                if aliases[0] in col_lower:
                    rename_dict[col] = req
                    found = True
                    break
            
        if not found:
            missing_cols.append(req)
            
    if missing_cols:
        raise ValueError(f"Could not find matching columns for: {', '.join(missing_cols)}. Please check your dataset headers.")
        
    df = df.rename(columns=rename_dict)
        
    df = df.dropna(subset=['Product Name', 'Date'])
    
    success_count = 0
    for _, row in df.iterrows():
        try:
            # Parse Date
            try:
                dt = parser.parse(str(row['Date'])).date()
            except Exception:
                continue

            product_name = str(row['Product Name']).strip()
            category = str(row['Product Category']).strip() if pd.notna(row['Product Category']) else 'General'

            sales_amt = clean_amount(row['Sales Amount'])
            revenue = clean_amount(row['Revenue'])
            qty = int(clean_amount(row['Quantity Sold']))

            # Get or create product
            product, _ = Product.objects.get_or_create(
                name=product_name,
                defaults={'category': category}
            )
            
            # Create Sales Record if not exists (to avoid duplicate on multiple uploads)
            # We assume uniqueness on product + date + sales amount for this simple system
            SalesRecord.objects.get_or_create(
                product=product,
                date=dt,
                sales_amount=sales_amt,
                defaults={
                    'quantity_sold': qty,
                    'revenue': revenue
                }
            )
            success_count += 1
        except Exception as e:
            continue
            
    return success_count


def process_csv(file):
    try:
        df = pd.read_csv(file)
        return process_dataframe(df)
    except Exception as e:
        raise ValueError(f"Failed to process CSV file: {str(e)}")


def process_pdf(file):
    try:
        with pdfplumber.open(file) as pdf:
            all_data = []
            for page in pdf.pages:
                table = page.extract_table()
                if table:
                    all_data.extend(table)
            
            if not all_data:
                raise ValueError("No table found in the uploaded PDF.")

            headers = all_data[0]
            data = all_data[1:]
            df = pd.DataFrame(data, columns=headers)
            
            return process_dataframe(df)
            
    except ValueError as ve:
        raise ve
    except Exception as e:
        raise ValueError(f"Failed to process PDF file. Ensure it contains a cleanly formatted text table. Error: {str(e)}")
