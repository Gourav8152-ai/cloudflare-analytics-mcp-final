#!/usr/bin/env python3
"""
Database initialization script for Render deployment.
Creates the DuckDB database and tables if they don't exist.
"""

import os
import duckdb
from datetime import datetime

def init_database():
    """Initialize the database with required tables."""
    
    # Use the same DB_PATH logic as main.py
    db_path = os.getenv("DB_PATH", os.path.join("miletech", "cloudflare_logs.duckdb"))
    
    print(f"Initializing database at: {db_path}")
    
    # Ensure directory exists
    os.makedirs(os.path.dirname(db_path), exist_ok=True)
    
    # Connect to DuckDB (creates file if it doesn't exist)
    conn = duckdb.connect(db_path)
    
    try:
        # Create worker_logs table with the schema your app expects
        conn.execute("""
            CREATE TABLE IF NOT EXISTS worker_logs (
                timestamp TIMESTAMP,
                requests INTEGER,
                errors INTEGER,
                cpu_time_p50 DOUBLE,
                cpu_time_p99 DOUBLE,
                status VARCHAR(10)
            )
        """)
        
        # Insert some sample data if table is empty
        count = conn.execute("SELECT COUNT(*) FROM worker_logs").fetchone()[0]
        if count == 0:
            print("Inserting sample data...")
            conn.execute("""
                INSERT INTO worker_logs VALUES 
                ('2024-01-01 10:00:00', 100, 2, 15.5, 45.2, '200'),
                ('2024-01-01 11:00:00', 150, 1, 12.3, 38.7, '200'),
                ('2024-01-01 12:00:00', 200, 5, 18.9, 52.1, '500')
            """)
            
        print("Database initialized successfully!")
        
        # Verify the setup
        tables = conn.execute("SHOW TABLES").fetchall()
        print(f"Available tables: {[table[0] for table in tables]}")
        
        row_count = conn.execute("SELECT COUNT(*) FROM worker_logs").fetchone()[0]
        print(f"worker_logs table has {row_count} rows")
        
    except Exception as e:
        print(f"Error initializing database: {e}")
        raise
    finally:
        conn.close()

if __name__ == "__main__":
    init_database()