# inspect_db.py
import duckdb

con = duckdb.connect("cloudflare_logs.duckdb")

# Total rows
count = con.execute("SELECT COUNT(*) FROM worker_logs").fetchone()[0]
print(f"Total rows: {count}")

# Show last 10 logs
rows = con.execute("""
    SELECT timestamp, script_name, requests, status 
    FROM worker_logs 
    ORDER BY timestamp DESC 
    LIMIT 20
""").fetchall()

for row in rows:
    print(row)