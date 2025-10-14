# Online E-Book Platform

microservices platform for managing an online e-book store.

---

## **Architecture Diagram**

```
┌─────────────────────────────────────────────────────────────────┐
│                        Client Layer                              │
│                  (Web/Mobile Applications)                       │
└────────────────────────────┬────────────────────────────────────┘
                             │
                             ▼
┌─────────────────────────────────────────────────────────────────┐
│                      API Gateway (Optional)                      │
└─────────────────────────────────────────────────────────────────┘
                             │
        ┌────────────────────┼────────────────────┐
        │                    │                    │
        ▼                    ▼                    ▼
┌──────────────┐    ┌──────────────┐    ┌──────────────┐
│ User Service │    │   Catalog    │    │    Order     │
│   Port 5000  │    │   Service    │    │   Service    │
│              │    │  Port 5001   │    │  Port 5002   │
│  - Register  │    │              │    │              │
│  - Login     │    │  - Products  │    │  - Orders    │
│  - Profile   │    │  - Inventory │    │  - Tracking  │
└──────┬───────┘    └──────┬───────┘    └──────┬───────┘
       │                   │                    │
       │                   │                    │
       │                   │                    ▼
       │                   │            ┌──────────────┐
       │                   │            │   Payment    │
       │                   │            │   Service    │
       │                   │            │  Port 5003   │
       │                   │            │              │
       │                   │            │  - Payments  │
       │                   │            │  - Billing   │
       │                   │            └──────┬───────┘
       │                   │                   │
       └───────────────────┼───────────────────┘
                           │
                           ▼
        ┌──────────────────────────────────────┐
        │         Redis Event Streams          │
        │                                      │
        │  - login_stream                      │
        │  - payment_stream                    │
        └──────────────────────────────────────┘
                           │
                           ▼
        ┌──────────────────────────────────────┐
        │         PostgreSQL Database          │
        │                                      │
        │  - users                             │
        │  - products                          │
        │  - orders                            │
        │  - order_items                       │
        │  - payments                          │
        └──────────────────────────────────────┘
```

---

## **Data Flow Diagram**

```
┌─────────┐
│  Buyer  │
└────┬────┘
     │
     │ 1. Register/Login
     ▼
┌──────────────┐
│ User Service │───────► Redis (login_stream)
└──────────────┘
     │
     │ 2. Browse Products
     ▼
┌──────────────┐
│   Catalog    │◄────────► PostgreSQL (products)
│   Service    │
└──────────────┘
     │
     │ 3. Create Order
     ▼
┌──────────────┐
│    Order     │◄────────► PostgreSQL (orders)
│   Service    │
└──────────────┘
     │
     │ 4. Make Payment
     ▼
┌──────────────┐
│   Payment    │◄────────► PostgreSQL (payments)
│   Service    │
└──────┬───────┘
       │
       │ 5. Publish Event
       ▼
    Redis (payment_stream)
       │
       │ 6. Update Order Status
       ▼
┌──────────────┐
│    Order     │
│   Service    │
└──────────────┘
```

---

## **Service Communication**

```
User Service ──────► Redis ──────► Catalog Service
                                   (Login Events)

Order Service ──────► Payment Service
                     (Payment Request)

Payment Service ────► Redis ──────► Order Service
                     (Payment Events)

All Services ◄──────► PostgreSQL
                     (Data Persistence)
```

---

## **Services**

### 1. User Service (Port: 5000)
User authentication and profile management.

**Endpoints:**
- `POST /register` - Register user
- `POST /login` - Login user
- `GET /users` - List all users
- `GET /users/<user_id>` - Get user details
- `PUT /users/<user_id>` - Update user
- `DELETE /users/<user_id>` - Delete user

---

### 2. Catalog Service (Port: 5001)
Product catalog management.

**Endpoints:**
- `POST /products` - Add product
- `GET /products` - List products
- `GET /products/<product_id>` - Get product
- `PUT /products/<product_id>` - Update product
- `DELETE /products/<product_id>` - Delete product
- `GET /products/seller/<seller_id>` - Get seller products

---

### 3. Order Service (Port: 5002)
Order management and tracking.

**Endpoints:**
- `POST /orders` - Create order
- `GET /orders` - List orders
- `GET /orders/<order_id>` - Get order
- `PUT /orders/<order_id>` - Update order
- `GET /orders/user/<user_id>` - Get user orders

---

### 4. Payment Service (Port: 5003)
Payment processing and billing reports.

**Endpoints:**
- `POST /payments` - Process payment
- `GET /payments` - List payments
- `GET /payments/<payment_id>` - Get payment
- `GET /payments/user/<user_id>` - Get user payments
- `GET /payments/order/<order_id>` - Get order payments
- `GET /billing/monthly` - Monthly billing report (Excel)
- `GET /billing/seller/<seller_id>` - Seller sales history (Excel)

---

## **Tech Stack**

- **Flask** - Web framework
- **PostgreSQL** - Database
- **Redis** - Event streaming
- **pandas** - Data processing
- **openpyxl** - Excel generation

---

## **Database Schema**

### Users
```sql
CREATE TABLE users (
    id SERIAL PRIMARY KEY,
    email VARCHAR(255) UNIQUE NOT NULL,
    password VARCHAR(255) NOT NULL,
    name VARCHAR(255) NOT NULL,
    role VARCHAR(20) NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

### Products
```sql
CREATE TABLE products (
    id SERIAL PRIMARY KEY,
    seller_id INTEGER REFERENCES users(id),
    title VARCHAR(255) NOT NULL,
    description TEXT,
    price DECIMAL(10, 2) NOT NULL,
    stock INTEGER DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

### Orders
```sql
CREATE TABLE orders (
    id SERIAL PRIMARY KEY,
    user_id INTEGER REFERENCES users(id),
    total DECIMAL(10, 2) NOT NULL,
    status VARCHAR(20) DEFAULT 'pending',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

### Order Items
```sql
CREATE TABLE order_items (
    id SERIAL PRIMARY KEY,
    order_id INTEGER REFERENCES orders(id),
    product_id INTEGER REFERENCES products(id),
    quantity INTEGER NOT NULL,
    price DECIMAL(10, 2) NOT NULL
);
```

### Payments
```sql
CREATE TABLE payments (
    id SERIAL PRIMARY KEY,
    order_id INTEGER REFERENCES orders(id),
    user_id INTEGER REFERENCES users(id),
    amount DECIMAL(10, 2) NOT NULL,
    method VARCHAR(50) NOT NULL,
    status VARCHAR(20) DEFAULT 'pending',
    gateway_ref VARCHAR(255),
    transaction_id VARCHAR(255) UNIQUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

---

## **Redis Events**

### Login Events
```
Stream: login_stream
Fields: user_id, email, timestamp
```

### Payment Events
```
Stream: payment_stream
Fields: payment_id, order_id, user_id, status, amount, timestamp
```

---

## **Setup**

### Prerequisites
- Python 3.8+
- PostgreSQL
- Redis

### Install
```bash
pip install flask flask-cors psycopg2-binary redis pandas openpyxl
```

### Database
```bash
createdb ebook_store
```

### Start Services
```bash
# Terminal 1
cd user_service && python app.py

# Terminal 2
cd catalog_service && python app.py

# Terminal 3
cd order_service && python app.py

# Terminal 4
cd payment_service && python app.py
```

---

## **Environment Variables**

```bash
DATABASE_URL=postgresql://postgres:password@localhost:5432/ebook_store
REDIS_URL=redis://localhost:6379/0
```

---

## **API Examples**

### Register User
```bash
curl -X POST http://localhost:5000/register \
  -H "Content-Type: application/json" \
  -d '{"email":"user@test.com","password":"pass123","name":"Test User","role":"buyer"}'
```

### Create Payment
```bash
curl -X POST http://localhost:5003/payments \
  -H "Content-Type: application/json" \
  -d '{"order_id":1,"user_id":1,"amount":99.99,"method":"card"}'
```

### Download Monthly Billing
```bash
curl "http://localhost:5003/billing/monthly?user_id=1&year=2025&month=10" -o billing.xlsx
```

### Download Seller History
```bash
curl "http://localhost:5003/billing/seller/1?year=2025&month=10" -o sales.xlsx
```

---

## **Service Flow**

1. User registers/logs in (User Service)
2. Seller adds products (Catalog Service)
3. Buyer creates order (Order Service)
4. Buyer makes payment (Payment Service)
5. Payment event published to Redis
6. Order status updated automatically

---

## **Health Check**

```bash
curl http://localhost:5000/health
curl http://localhost:5001/health
curl http://localhost:5002/health
curl http://localhost:5003/health
```

---

## **Project Structure**

```
Online-E-Book/
├── user_service/
│   ├── app.py
│   └── requirements.txt
├── catalog_service/
│   ├── app.py
│   └── requirements.txt
├── order_service/
│   ├── app.py
│   └── requirements.txt
├── payment_service/
│   ├── app.py
│   └── requirements.txt
└── README.md
```

---