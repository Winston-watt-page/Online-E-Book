from flask import Flask, request, jsonify, send_file
from flask_cors import CORS
import psycopg2
from psycopg2.extras import RealDictCursor
import redis
import logging
from datetime import datetime
import os
import pandas as pd
from io import BytesIO
import random

app = Flask(__name__)
CORS(app)

DATABASE_URL = os.getenv('DATABASE_URL', 'postgresql://postgres:password@localhost:5432/ebook_store')
REDIS_URL = os.getenv('REDIS_URL', 'redis://localhost:6379/0')

try:
    conn = psycopg2.connect(DATABASE_URL)
    logging.info("Connected to PostgreSQL database successfully")
except Exception as e:
    logging.error(f"Database connection failed: {e}")
    conn = None

try:
    r = redis.Redis.from_url(REDIS_URL, decode_responses=True)
    r.ping()
    logging.info("Connected to Redis successfully")
except Exception as e:
    logging.error(f"Redis connection failed: {e}")
    r = None

PAYMENT_STREAM_KEY = "payment_stream"
logging.basicConfig(level=logging.INFO)

def init_db():
    if not conn:
        return
    
    cursor = conn.cursor()
    
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS payments (
            id SERIAL PRIMARY KEY,
            order_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            amount DECIMAL(10, 2) NOT NULL,
            method VARCHAR(50) NOT NULL,
            status VARCHAR(20) NOT NULL DEFAULT 'pending',
            gateway_ref VARCHAR(255),
            transaction_id VARCHAR(255) UNIQUE,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    
    conn.commit()
    cursor.close()
    logging.info("Payments table initialized")

def process_payment(amount, method):
    import time
    time.sleep(0.3)
    
    success = random.random() < 0.95
    
    if success:
        transaction_id = f"TXN_{datetime.now().strftime('%Y%m%d%H%M%S')}_{random.randint(1000, 9999)}"
        return {
            "success": True,
            "transaction_id": transaction_id,
            "gateway_ref": f"GW_{transaction_id}",
            "message": "Payment processed successfully"
        }
    else:
        return {
            "success": False,
            "transaction_id": None,
            "gateway_ref": None,
            "message": "Payment failed"
        }

def publish_payment_event(payment_data):
    if not r:
        return
    
    try:
        r.xadd(PAYMENT_STREAM_KEY, {
            'payment_id': str(payment_data['id']),
            'order_id': str(payment_data['order_id']),
            'user_id': str(payment_data['user_id']),
            'status': payment_data['status'],
            'amount': str(payment_data['amount']),
            'timestamp': datetime.now().isoformat()
        })
        logging.info(f"Published payment event: {payment_data['id']}")
    except Exception as e:
        logging.error(f"Failed to publish payment event: {e}")

@app.route('/payments', methods=['POST'])
def create_payment():
    if not conn:
        return jsonify({"error": "Database connection failed"}), 500
    
    data = request.json
    order_id = data.get('order_id')
    user_id = data.get('user_id')
    amount = data.get('amount')
    method = data.get('method', 'card')
    
    if not order_id or not user_id or not amount:
        return jsonify({"error": "order_id, user_id and amount are required"}), 400
    
    result = process_payment(amount, method)
    
    cursor = conn.cursor(cursor_factory=RealDictCursor)
    
    try:
        cursor.execute("""
            INSERT INTO payments (order_id, user_id, amount, method, status, gateway_ref, transaction_id)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            RETURNING *
        """, (
            order_id,
            user_id,
            amount,
            method,
            'success' if result['success'] else 'failed',
            result['gateway_ref'],
            result['transaction_id']
        ))
        
        payment = cursor.fetchone()
        conn.commit()
        
        publish_payment_event(dict(payment))
        
        cursor.close()
        
        return jsonify({
            "message": result['message'],
            "payment": dict(payment)
        }), 201 if result['success'] else 400
        
    except Exception as e:
        conn.rollback()
        cursor.close()
        logging.error(f"Payment creation failed: {e}")
        return jsonify({"error": str(e)}), 500

@app.route('/payments', methods=['GET'])
def get_payments():
    if not conn:
        return jsonify({"error": "Database connection failed"}), 500
    
    cursor = conn.cursor(cursor_factory=RealDictCursor)
    
    try:
        cursor.execute("SELECT * FROM payments ORDER BY created_at DESC")
        payments = cursor.fetchall()
        cursor.close()
        
        return jsonify([dict(p) for p in payments]), 200
        
    except Exception as e:
        cursor.close()
        return jsonify({"error": str(e)}), 500

@app.route('/payments/<int:payment_id>', methods=['GET'])
def get_payment(payment_id):
    if not conn:
        return jsonify({"error": "Database connection failed"}), 500
    
    cursor = conn.cursor(cursor_factory=RealDictCursor)
    
    try:
        cursor.execute("SELECT * FROM payments WHERE id = %s", (payment_id,))
        payment = cursor.fetchone()
        cursor.close()
        
        if not payment:
            return jsonify({"error": "Payment not found"}), 404
        
        return jsonify(dict(payment)), 200
        
    except Exception as e:
        cursor.close()
        return jsonify({"error": str(e)}), 500

@app.route('/payments/user/<int:user_id>', methods=['GET'])
def get_user_payments(user_id):
    if not conn:
        return jsonify({"error": "Database connection failed"}), 500
    
    cursor = conn.cursor(cursor_factory=RealDictCursor)
    
    try:
        cursor.execute("""
            SELECT * FROM payments 
            WHERE user_id = %s 
            ORDER BY created_at DESC
        """, (user_id,))
        
        payments = cursor.fetchall()
        cursor.close()
        
        return jsonify([dict(p) for p in payments]), 200
        
    except Exception as e:
        cursor.close()
        return jsonify({"error": str(e)}), 500

@app.route('/payments/order/<int:order_id>', methods=['GET'])
def get_order_payments(order_id):
    if not conn:
        return jsonify({"error": "Database connection failed"}), 500
    
    cursor = conn.cursor(cursor_factory=RealDictCursor)
    
    try:
        cursor.execute("""
            SELECT * FROM payments 
            WHERE order_id = %s 
            ORDER BY created_at DESC
        """, (order_id,))
        
        payments = cursor.fetchall()
        cursor.close()
        
        return jsonify([dict(p) for p in payments]), 200
        
    except Exception as e:
        cursor.close()
        return jsonify({"error": str(e)}), 500

@app.route('/billing/monthly', methods=['GET'])
def get_monthly_billing():
    if not conn:
        return jsonify({"error": "Database connection failed"}), 500
    
    user_id = request.args.get('user_id', type=int)
    year = request.args.get('year', type=int)
    month = request.args.get('month', type=int)
    
    if not year or not month:
        return jsonify({"error": "year and month required"}), 400
    
    cursor = conn.cursor(cursor_factory=RealDictCursor)
    
    try:
        start_date = datetime(year, month, 1)
        if month == 12:
            end_date = datetime(year + 1, 1, 1)
        else:
            end_date = datetime(year, month + 1, 1)
        
        if user_id:
            cursor.execute("""
                SELECT * FROM payments 
                WHERE user_id = %s 
                AND created_at >= %s 
                AND created_at < %s
                AND status = 'success'
                ORDER BY created_at DESC
            """, (user_id, start_date, end_date))
        else:
            cursor.execute("""
                SELECT * FROM payments 
                WHERE created_at >= %s 
                AND created_at < %s
                AND status = 'success'
                ORDER BY created_at DESC
            """, (start_date, end_date))
        
        payments = cursor.fetchall()
        cursor.close()
        
        if not payments:
            return jsonify({"error": "No payments found"}), 404
        
        df = pd.DataFrame([dict(p) for p in payments])
        df['created_at'] = pd.to_datetime(df['created_at']).dt.strftime('%Y-%m-%d %H:%M:%S')
        
        output = BytesIO()
        with pd.ExcelWriter(output, engine='openpyxl') as writer:
            df.to_excel(writer, sheet_name='Payments', index=False)
            
            summary = pd.DataFrame({
                'Metric': ['Total Payments', 'Total Amount'],
                'Value': [len(df), f"${df['amount'].sum():.2f}"]
            })
            summary.to_excel(writer, sheet_name='Summary', index=False)
        
        output.seek(0)
        
        filename = f"billing_{year}_{month:02d}"
        if user_id:
            filename += f"_user_{user_id}"
        filename += ".xlsx"
        
        return send_file(
            output,
            mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            as_attachment=True,
            download_name=filename
        )
        
    except Exception as e:
        cursor.close()
        return jsonify({"error": str(e)}), 500

@app.route('/billing/seller/<int:seller_id>', methods=['GET'])
def get_seller_history(seller_id):
    if not conn:
        return jsonify({"error": "Database connection failed"}), 500
    
    year = request.args.get('year', type=int)
    month = request.args.get('month', type=int)
    
    cursor = conn.cursor(cursor_factory=RealDictCursor)
    
    try:
        query = """
            SELECT 
                p.id as payment_id,
                p.order_id,
                p.amount,
                p.created_at,
                o.user_id as buyer_id
            FROM payments p
            JOIN orders o ON p.order_id = o.id
            WHERE o.id IN (
                SELECT DISTINCT oi.order_id 
                FROM order_items oi
                JOIN products prod ON oi.product_id = prod.id
                WHERE prod.seller_id = %s
            )
            AND p.status = 'success'
        """
        
        params = [seller_id]
        
        if year and month:
            start_date = datetime(year, month, 1)
            if month == 12:
                end_date = datetime(year + 1, 1, 1)
            else:
                end_date = datetime(year, month + 1, 1)
            
            query += " AND p.created_at >= %s AND p.created_at < %s"
            params.extend([start_date, end_date])
        
        query += " ORDER BY p.created_at DESC"
        
        cursor.execute(query, params)
        sales = cursor.fetchall()
        cursor.close()
        
        if not sales:
            return jsonify({"error": "No sales found"}), 404
        
        df = pd.DataFrame([dict(s) for s in sales])
        df['created_at'] = pd.to_datetime(df['created_at']).dt.strftime('%Y-%m-%d %H:%M:%S')
        
        output = BytesIO()
        with pd.ExcelWriter(output, engine='openpyxl') as writer:
            df.to_excel(writer, sheet_name='Sales', index=False)
            
            summary = pd.DataFrame({
                'Metric': ['Total Sales', 'Total Revenue'],
                'Value': [len(df), f"${df['amount'].sum():.2f}"]
            })
            summary.to_excel(writer, sheet_name='Summary', index=False)
        
        output.seek(0)
        
        filename = f"seller_{seller_id}_sales"
        if year and month:
            filename += f"_{year}_{month:02d}"
        filename += ".xlsx"
        
        return send_file(
            output,
            mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            as_attachment=True,
            download_name=filename
        )
        
    except Exception as e:
        cursor.close()
        return jsonify({"error": str(e)}), 500

@app.route('/health', methods=['GET'])
def health():
    return jsonify({"status": "ok", "service": "payment_service"}), 200

if __name__ == '__main__':
    init_db()
    app.run(host='0.0.0.0', port=5003, debug=True)