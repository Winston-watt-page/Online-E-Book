from flask import Flask, request, jsonify
import psycopg2
from psycopg2.extras import RealDictCursor
import redis
import threading
import time
from datetime import datetime, timedelta
import logging

app = Flask(__name__)

try:
    conn = psycopg2.connect(
        database='order_db',
        user='postgres',
        password='wins10',
        host='localhost',
        port=5432
    )
    cursor = conn.cursor(cursor_factory=RealDictCursor)
except Exception as e:
    print(f"Database connection failed: {e}")
    exit(1)

r = redis.Redis(host='localhost', port=6379, db=0)
STREAM_KEY = "login_stream"

logging.basicConfig(level=logging.INFO)

stop_consumer = False

def consume_login_events():
    while not stop_consumer:
        try:
            messages = r.xread({STREAM_KEY: '0-0'}, count=5, block=10000)  
            if messages:
                for stream, msgs in messages:
                    for message_id, fields in msgs:
                        user_id = fields.get(b'user_id', b'').decode('utf-8')
                        email = fields.get(b'email', b'').decode('utf-8')
                        status = fields.get(b'status', b'').decode('utf-8')
                        timestamp = fields.get(b'timestamp', b'').decode('utf-8')
                        logging.info(f"Login event: user_id={user_id}, email={email}, status={status}, timestamp={timestamp}")
        except Exception as e:
            print(f"Error in consumer: {e}")
        time.sleep(1)

threading.Thread(target=consume_login_events, daemon=True).start()

def is_logged_in(email_check=None, admin=False):
    events = r.xrevrange(STREAM_KEY, count=50)
    now = datetime.utcnow()
    for event_id, fields in events:
        email = fields.get(b'email', b'').decode('utf-8').lower()
        status = fields.get(b'status', b'').decode('utf-8')
        timestamp = fields.get(b'timestamp', b'').decode('utf-8')
        if status == 'success':
            login_time = datetime.fromisoformat(timestamp)
            if now - login_time < timedelta(minutes=5):
                if admin:
                    if email == 'admin@example.com':
                        return True
                elif email_check:
                    if email == email_check.lower():
                        return True
                else:
                    return True
    return False

@app.route('/orders', methods=['POST'])
def create_order():
    if not is_logged_in():
        return jsonify({"message": "Access denied: Login required"}), 403
    data = request.json
    user_id = data.get('user_id')
    product_id = data.get('product_id')
    quantity = data.get('quantity')
    if not all([user_id, product_id, quantity]):
        return jsonify({"message": "Fields required: user_id, product_id, quantity"}), 400
    try:
        cursor.execute(
            """
            INSERT INTO orders (user_id, product_id, quantity, created_at)
            VALUES (%s, %s, %s, %s) RETURNING id
            """,
            (user_id, product_id, quantity, datetime.utcnow())
        )
        order_id = cursor.fetchone()['id']
        conn.commit()
        return jsonify({"message": "Order created successfully", "order_id": order_id}), 201
    except Exception as e:
        conn.rollback()
        return jsonify({"message": f"Failed to create order: {str(e)}"}), 500

@app.route('/orders', methods=['GET'])
def get_orders():
    if not is_logged_in():
        return jsonify({"message": "Access denied: Login required"}), 403
    try:
        cursor.execute("SELECT * FROM orders ORDER BY created_at DESC")
        orders = cursor.fetchall()
        return jsonify(orders), 200
    except Exception as e:
        return jsonify({"message": f"Error fetching orders: {str(e)}"}), 500

@app.route('/orders/<int:order_id>', methods=['GET'])
def get_order(order_id):
    if not is_logged_in():
        return jsonify({"message": "Access denied: Login required"}), 403
    try:
        cursor.execute("SELECT * FROM orders WHERE id=%s", (order_id,))
        order = cursor.fetchone()
        if not order:
            return jsonify({"message": "Order not found"}), 404
        return jsonify(order), 200
    except Exception as e:
        return jsonify({"message": f"Error fetching order: {str(e)}"}), 500

@app.route('/orders/<int:order_id>', methods=['PUT'])
def update_order(order_id):
    if not is_logged_in(admin=True):
        return jsonify({"message": "Access denied: Admin login required"}), 403
    data = request.json
    fields = []
    values = []
    for col in ['user_id', 'product_id', 'quantity']:
        if data.get(col) is not None:
            fields.append(f"{col}=%s")
            values.append(data[col])
    if not fields:
        return jsonify({"message": "No fields provided for update"}), 400
    values.append(order_id)
    try:
        cursor.execute(f"UPDATE orders SET {', '.join(fields)}, updated_at=%s WHERE id=%s RETURNING id",
                       (*values[:-1], datetime.utcnow(), values[-1]))
        updated = cursor.fetchone()
        if not updated:
            return jsonify({"message": "Order not found"}), 404
        conn.commit()
        return jsonify({"message": "Order updated successfully", "order_id": updated['id']}), 200
    except Exception as e:
        conn.rollback()
        return jsonify({"message": f"Failed to update order: {str(e)}"}), 500

@app.route('/orders/<int:order_id>', methods=['DELETE'])
def delete_order(order_id):
    if not is_logged_in(admin=True):
        return jsonify({"message": "Access denied: Admin login required"}), 403
    try:
        cursor.execute("DELETE FROM orders WHERE id=%s RETURNING id", (order_id,))
        deleted = cursor.fetchone()
        if not deleted:
            return jsonify({"message": "Order not found"}), 404
        conn.commit()
        return jsonify({"message": "Order deleted successfully", "order_id": deleted['id']}), 200
    except Exception as e:
        conn.rollback()
        return jsonify({"message": f"Failed to delete order: {str(e)}"}), 500

@app.route('/')
def home():
    return "Order Service Running"

if __name__ == "__main__":
    app.run(port=5002, debug=True)