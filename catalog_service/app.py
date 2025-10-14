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
        database='catalog_db',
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

@app.route('/products', methods=['POST'])
def add_product():
    if not is_logged_in(admin=True):
        return jsonify({"message": "Access denied: Admin login required"}), 403
    data = request.json
    name = data.get('name')
    description = data.get('description')
    price = data.get('price')
    quantity = data.get('quantity')
    image = data.get('image', None)
    if not all([name, description, price, quantity]):
        return jsonify({"message": "Fields required: name, description, price, quantity"}), 400
    try:
        cursor.execute(
            """
            INSERT INTO products (name, description, price, quantity, image, created_at)
            VALUES (%s, %s, %s, %s, %s, %s) RETURNING id
            """,
            (name, description, price, quantity, image, datetime.utcnow())
        )
        product_id = cursor.fetchone()['id']
        conn.commit()
        return jsonify({"message": "Product added successfully", "product_id": product_id}), 201
    except Exception as e:
        conn.rollback()
        return jsonify({"message": f"Failed to add product: {str(e)}"}), 500

@app.route('/products', methods=['GET'])
def get_products():
    if not is_logged_in():
        return jsonify({"message": "Access denied: Login required"}), 403
    try:
        cursor.execute("SELECT * FROM products ORDER BY created_at DESC")
        products = cursor.fetchall()
        return jsonify(products), 200
    except Exception as e:
        return jsonify({"message": f"Error fetching products: {str(e)}"}), 500

@app.route('/products/<int:product_id>', methods=['GET'])
def get_product(product_id):
    if not is_logged_in():
        return jsonify({"message": "Access denied: Login required"}), 403
    try:
        cursor.execute("SELECT * FROM products WHERE id=%s", (product_id,))
        product = cursor.fetchone()
        if not product:
            return jsonify({"message": "Product not found"}), 404
        return jsonify(product), 200
    except Exception as e:
        return jsonify({"message": f"Error fetching product: {str(e)}"}), 500

@app.route('/products/<int:product_id>', methods=['PUT'])
def update_product(product_id):
    if not is_logged_in(admin=True):
        return jsonify({"message": "Access denied: Admin login required"}), 403
    data = request.json
    fields = []
    values = []
    for col in ['name', 'description', 'price', 'quantity', 'image']:
        if data.get(col) is not None:
            fields.append(f"{col}=%s")
            values.append(data[col])
    if not fields:
        return jsonify({"message": "No fields provided for update"}), 400
    values.append(product_id)
    try:
        cursor.execute(f"UPDATE products SET {', '.join(fields)}, updated_at=%s WHERE id=%s RETURNING id",
                       (*values[:-1], datetime.utcnow(), values[-1]))
        updated = cursor.fetchone()
        if not updated:
            return jsonify({"message": "Product not found"}), 404
        conn.commit()
        return jsonify({"message": "Product updated successfully", "product_id": updated['id']}), 200
    except Exception as e:
        conn.rollback()
        return jsonify({"message": f"Failed to update product: {str(e)}"}), 500

@app.route('/products/<int:product_id>', methods=['DELETE'])
def delete_product(product_id):
    if not is_logged_in(admin=True):
        return jsonify({"message": "Access denied: Admin login required"}), 403
    try:
        cursor.execute("DELETE FROM products WHERE id=%s RETURNING id", (product_id,))
        deleted = cursor.fetchone()
        if not deleted:
            return jsonify({"message": "Product not found"}), 404
        conn.commit()
        return jsonify({"message": "Product deleted successfully", "product_id": deleted['id']}), 200
    except Exception as e:
        conn.rollback()
        return jsonify({"message": f"Failed to delete product: {str(e)}"}), 500

@app.route('/')
def home():
    return "Catalog Service Running"

if __name__ == "__main__":
    app.run(port=5001, debug=True)