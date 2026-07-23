import os
from dotenv import load_dotenv
from sqlalchemy import create_engine, text

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")

if not DATABASE_URL:
    raise RuntimeError("DATABASE_URL is missing. Please set it in .env")

engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,
)

with engine.begin() as conn:
    conn.execute(text("DROP TABLE IF EXISTS service_cases;"))
    conn.execute(text("DROP TABLE IF EXISTS transactions;"))
    conn.execute(text("DROP TABLE IF EXISTS customers;"))

    conn.execute(text("""
    CREATE TABLE customers (
        customer_id VARCHAR(50) PRIMARY KEY,
        name VARCHAR(100),
        account_type VARCHAR(50),
        kyc_status VARCHAR(50),
        risk_segment VARCHAR(50),
        preferred_channel VARCHAR(50),
        credit_score INT,
        monthly_salary INT,
        relationship_years INT
    );
    """))

    conn.execute(text("""
    CREATE TABLE transactions (
        transaction_id VARCHAR(50) PRIMARY KEY,
        customer_id VARCHAR(50),
        txn_date DATE,
        description VARCHAR(255),
        amount INT,
        status VARCHAR(50),
        merchant VARCHAR(100),
        category VARCHAR(50)
    );
    """))

    conn.execute(text("""
    CREATE TABLE service_cases (
        case_id VARCHAR(100) PRIMARY KEY,
        customer_id VARCHAR(50),
        case_type VARCHAR(100),
        summary TEXT,
        transaction_id VARCHAR(50),
        status VARCHAR(50),
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    """))

    conn.execute(text("""
    INSERT INTO customers VALUES
    (
        'CUST1001',
        'Rahul Sharma',
        'Savings',
        'verified',
        'low',
        'email',
        760,
        120000,
        4
    );
    """))

    conn.execute(text("""
    INSERT INTO transactions VALUES
    ('TXN9001', 'CUST1001', '2026-06-28', 'Amazon Purchase', 3499, 'settled', 'Amazon', 'shopping'),
    ('TXN9002', 'CUST1001', '2026-06-30', 'Credit Card Late Fee', 950, 'posted', 'Bank Credit Card', 'fee'),
    ('TXN9003', 'CUST1001', '2026-07-02', 'Restaurant Payment', 1200, 'settled', 'BBQ Nation', 'food'),
    ('TXN9004', 'CUST1001', '2026-07-03', 'Duplicate POS Debit', 2200, 'settled', 'City Electronics', 'card');
    """))

print("Neon Postgres banking database initialized successfully.")
