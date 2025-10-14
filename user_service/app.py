from flask import Flask, request, jsonify
import psycopg2
from psycopg2.extras import RealDictCursor
from werkzeug.security import generate_password_hash, check_password_hash
import redis
from datetime import datetime

app = Flask(__name__)

def connect_db():
    try:
        conn = psycopg2.connect(
            dbname="user_db",
            host="localhost",
            user="postgres",
            password="wins10",
            port="5432"
        )
        return conn
    except Exception as e:
        print(f"Database connection failed: {e}")
        return None

try:
    r = redis.Redis(host='localhost', port=6379, db=0)
    STREAM_KEY = "login_stream"
except Exception as e:
    print(f"Redis connection failed: {e}")
    r = None

@app.route('/register', methods=['POST'])
def register():
    data = request.get_json()
    fname = data.get('first_name')
    lname = data.get('last_name')
    email = data.get('email')
    phone = data.get('phone')
    password = data.get('password')
    cpassword = data.get('confirm_password')

    if not all([fname, lname, email, phone, password, cpassword]):
        return jsonify({"message": "All fields are required"}), 400
    if password != cpassword:
        return jsonify({"message": "Password and Confirm Password should be the same"}), 400

    hashed_password = generate_password_hash(password)
    conn = connect_db()
    if not conn:
        return jsonify({"message": "Database connection error"}), 500

    try:
        cur = conn.cursor()
        cur.execute("INSERT INTO users (first_name, last_name, email, phone_number, password) VALUES (%s, %s, %s, %s, %s) RETURNING id", (fname, lname, email, phone, hashed_password))
        user_id = cur.fetchone()[0]
        conn.commit()
        cur.close()
        conn.close()
        return jsonify({"message": "Registration successful!", "user_id": user_id}), 201
    except Exception as e:
        conn.rollback()
        return jsonify({"message": f"Registration failed: {str(e)}"}), 500

@app.route('/login', methods=['POST'])
def login():
    data = request.get_json()
    email = data.get('email')
    password = data.get('password')

    if not email or not password:
        return jsonify({"message": "Email and password are required"}), 400

    conn = connect_db()
    if not conn:
        return jsonify({"message": "Database connection error"}), 500

    try:
        cur = conn.cursor()
        cur.execute("SELECT id, email, password FROM users WHERE email=%s", (email,))
        user = cur.fetchone()
        cur.close()
        conn.close()
    except Exception as e:
        return jsonify({"message": f"Database error: {str(e)}"}), 500

    if user:
        db_id, db_email, db_password = user
        if check_password_hash(db_password, password):
            if r:
                try:
                    r.xadd(STREAM_KEY, {
                        "user_id": str(db_id),
                        "email": db_email,
                        "status": "success",
                        "timestamp": datetime.utcnow().isoformat()
                    })
                except Exception as e:
                    return jsonify({"message": f"Redis error: {str(e)}"}), 500
            return jsonify({"message": "Login successful", "user_id": db_id}), 200
        else:
            return jsonify({"message": "Wrong password"}), 401
    else:
        return jsonify({"message": "User not found"}), 404

@app.route('/')
def home():
    return "Login Service Running"

if __name__ == "__main__":
    app.run(port=5000, debug=True)
