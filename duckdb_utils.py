import duckdb
import os
from datetime import datetime

DB_PATH = "cloudflare_logs.duckdb"

def init_db():
    """Initialize the DuckDB database and create/update tables as needed."""
    try:
        with duckdb.connect(DB_PATH) as con:
            # Check if table exists and get its schema
            try:
                columns = con.execute("DESCRIBE worker_logs").fetchall()
                existing_columns = [col[0] for col in columns]
                print(f"Existing table columns: {existing_columns}")
                
                # Check if we need to migrate the schema
                required_columns = ['status', 'subrequests', 'cpu_time_p50', 'cpu_time_p99']
                missing_columns = [col for col in required_columns if col not in existing_columns]
                
                if missing_columns:
                    print(f"Migrating database schema. Adding columns: {missing_columns}")
                    
                    # Add missing columns
                    if 'status' in missing_columns:
                        con.execute("ALTER TABLE worker_logs ADD COLUMN status VARCHAR DEFAULT 'unknown'")
                    if 'subrequests' in missing_columns:
                        con.execute("ALTER TABLE worker_logs ADD COLUMN subrequests INTEGER DEFAULT 0")
                    if 'cpu_time_p50' in missing_columns:
                        con.execute("ALTER TABLE worker_logs ADD COLUMN cpu_time_p50 DOUBLE DEFAULT 0")
                    if 'cpu_time_p99' in missing_columns:
                        con.execute("ALTER TABLE worker_logs ADD COLUMN cpu_time_p99 DOUBLE DEFAULT 0")
                    
                    print(" Database schema migrated successfully")
                else:
                    print(" Database schema is up to date")
                    
            except Exception:
                # Table doesn't exist, create it with the full schema
                print("Creating new worker_logs table...")
                con.execute("""
                    CREATE TABLE worker_logs (
                        timestamp TIMESTAMP,
                        script_name VARCHAR,
                        status VARCHAR,
                        requests INTEGER,
                        errors INTEGER,
                        subrequests INTEGER,
                        cpu_time_p50 DOUBLE,
                        cpu_time_p99 DOUBLE,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    );
                """)
                print(" New table created")
            
            # Create indexes for better query performance
            con.execute("""
                CREATE INDEX IF NOT EXISTS idx_worker_logs_timestamp 
                ON worker_logs(timestamp);
            """)
            
            con.execute("""
                CREATE INDEX IF NOT EXISTS idx_worker_logs_script 
                ON worker_logs(script_name);
            """)
            
    except Exception as e:
        print(f"Error initializing database: {e}")
        raise

def insert_logs(logs):
    """Insert logs into the database with duplicate prevention."""
    if not logs:
        print("No logs to insert")
        return
        
    try:
        with duckdb.connect(DB_PATH) as con:
            # Filter out duplicates based on timestamp, script_name, and status
            new_logs = []
            duplicate_count = 0
            
            for log in logs:
                # Check if this exact entry already exists
                existing = con.execute("""
                    SELECT COUNT(*) FROM worker_logs 
                    WHERE timestamp = ? AND script_name = ? AND status = ?
                """, (log["timestamp"], log["script_name"], log["status"])).fetchone()[0]
                
                if existing == 0:
                    new_logs.append((
                        log["timestamp"],
                        log["script_name"],
                        log["status"],
                        log["requests"],
                        log["errors"],
                        log["subrequests"],
                        log["cpu_time_p50"],
                        log["cpu_time_p99"]
                    ))
                else:
                    duplicate_count += 1
            
            if new_logs:
                # Batch insert only new logs
                con.executemany("""
                    INSERT INTO worker_logs (timestamp, script_name, status, requests, errors, subrequests, cpu_time_p50, cpu_time_p99)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """, new_logs)
                
                print(f"Successfully inserted {len(new_logs)} new log entries")
            else:
                print("No new log entries to insert")
            
            if duplicate_count > 0:
                print(f"Skipped {duplicate_count} duplicate entries")
            
    except Exception as e:
        print(f"Error inserting logs: {e}")
        raise

def compute_metrics():
    """Compute and display various metrics from the stored logs."""
    try:
        with duckdb.connect(DB_PATH) as con:
            print("\n" + "="*50)
            print(" CLOUDFLARE WORKER METRICS")
            print("="*50)
            
            # Overall metrics
            result = con.execute("""
                SELECT 
                    COUNT(*) as entries,
                    SUM(requests) as total_requests,
                    SUM(errors) as total_errors,
                    SUM(subrequests) as total_subrequests,
                    CASE 
                        WHEN SUM(requests) > 0 THEN ROUND(100.0 * SUM(errors)::FLOAT / SUM(requests), 2)
                        ELSE 0 
                    END as error_rate_percent,
                    ROUND(AVG(cpu_time_p50), 2) as avg_cpu_time_p50,
                    ROUND(AVG(cpu_time_p99), 2) as avg_cpu_time_p99,
                    MIN(timestamp) as earliest_log,
                    MAX(timestamp) as latest_log
                FROM worker_logs
            """).fetchone()
            
            if result[0] == 0:
                print("No data found in database")
                return
                
            print(f" Overall Statistics:")
            print(f"   Total log entries       : {result[0]:,}")
            print(f"   Total requests          : {result[1]:,}")
            print(f"   Total errors            : {result[2]:,}")
            print(f"   Total subrequests       : {result[3]:,}")
            print(f"   Error rate (%)          : {result[4]}%")
            print(f"   Avg. CPU time P50 (ms)  : {result[5]}")
            print(f"   Avg. CPU time P99 (ms)  : {result[6]}")
            print(f"   Data range              : {result[7]} to {result[8]}")
            
            # Recent activity (last 24 hours)
            print(f"\n Recent Activity (Last 24 Hours):")
            recent_result = con.execute("""
                SELECT 
                    COUNT(*) as entries,
                    SUM(requests) as total_requests,
                    SUM(errors) as total_errors,
                    SUM(subrequests) as total_subrequests,
                    CASE 
                        WHEN SUM(requests) > 0 THEN ROUND(100.0 * SUM(errors)::FLOAT / SUM(requests), 2)
                        ELSE 0 
                    END as error_rate_percent
                FROM worker_logs 
                WHERE timestamp >= NOW() - INTERVAL '24 hours'
            """).fetchone()
            
            print(f"   Recent entries          : {recent_result[0]:,}")
            print(f"   Recent requests         : {recent_result[1]:,}")
            print(f"   Recent errors           : {recent_result[2]:,}")
            print(f"   Recent subrequests      : {recent_result[3]:,}")
            print(f"   Recent error rate (%)   : {recent_result[4]}%")
            
            # Top error periods
            print(f"\n  Error Analysis:")
            error_periods = con.execute("""
                SELECT 
                    DATE_TRUNC('hour', timestamp) as hour,
                    SUM(requests) as requests,
                    SUM(errors) as errors,
                    ROUND(100.0 * SUM(errors)::FLOAT / SUM(requests), 2) as error_rate
                FROM worker_logs 
                WHERE errors > 0
                GROUP BY DATE_TRUNC('hour', timestamp)
                ORDER BY error_rate DESC
                LIMIT 5
            """).fetchall()
            
            if error_periods:
                print("   Top 5 hours with highest error rates:")
                for period in error_periods:
                    print(f"   {period[0]}: {period[2]} errors / {period[1]} requests ({period[3]}%)")
            else:
                print("   No errors found in the data! ")
            
            # Performance analysis
            print(f"\n Performance Analysis:")
            perf_result = con.execute("""
                SELECT 
                    MIN(cpu_time_p50) as min_cpu_time_p50,
                    MAX(cpu_time_p50) as max_cpu_time_p50,
                    ROUND(AVG(cpu_time_p50), 2) as avg_cpu_time_p50,
                    ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY cpu_time_p50), 2) as median_cpu_time_p50,
                    MIN(cpu_time_p99) as min_cpu_time_p99,
                    MAX(cpu_time_p99) as max_cpu_time_p99,
                    ROUND(AVG(cpu_time_p99), 2) as avg_cpu_time_p99
                FROM worker_logs
                WHERE cpu_time_p50 > 0 OR cpu_time_p99 > 0
            """).fetchone()
            
            if perf_result and perf_result[0] is not None:
                print(f"   CPU Time P50 (ms):")
                print(f"     Min / Max / Avg       : {perf_result[0]} / {perf_result[1]} / {perf_result[2]}")
                print(f"     Median                : {perf_result[3]}")
                print(f"   CPU Time P99 (ms):")
                print(f"     Min / Max / Avg       : {perf_result[4]} / {perf_result[5]} / {perf_result[6]}")
            else:
                print("   No performance data available")
            
            print("="*50)
            
    except Exception as e:
        print(f"Error computing metrics: {e}")
        raise

def get_logs_by_timerange(hours_back=24):
    """Get logs within a specific time range."""
    try:
        with duckdb.connect(DB_PATH) as con:
            return con.execute("""
                SELECT * FROM worker_logs 
                WHERE timestamp >= NOW() - INTERVAL ? hours
                ORDER BY timestamp DESC
            """, (hours_back,)).fetchall()
    except Exception as e:
        print(f"Error fetching logs: {e}")
        return []

def cleanup_old_logs(days_to_keep=30):
    """Clean up logs older than specified days."""
    try:
        with duckdb.connect(DB_PATH) as con:
            result = con.execute("""
                DELETE FROM worker_logs 
                WHERE timestamp < NOW() - INTERVAL ? days
            """, (days_to_keep,))
            
            deleted_count = result.rowcount if hasattr(result, 'rowcount') else 0
            print(f"Cleaned up {deleted_count} old log entries (older than {days_to_keep} days)")
            
    except Exception as e:
        print(f"Error cleaning up logs: {e}")
        raise

def get_db_info():
    """Get information about the database."""
    try:
        with duckdb.connect(DB_PATH) as con:
            # Get table info
            tables = con.execute("SHOW TABLES").fetchall()
            print(f"Database: {DB_PATH}")
            print(f"Tables: {[table[0] for table in tables]}")
            
            # Get row count
            count = con.execute("SELECT COUNT(*) FROM worker_logs").fetchone()[0]
            print(f"Total records: {count:,}")
            
            # Get database size
            if os.path.exists(DB_PATH):
                size_mb = os.path.getsize(DB_PATH) / (1024 * 1024)
                print(f"Database size: {size_mb:.2f} MB")
                
    except Exception as e:
        print(f"Error getting database info: {e}")

if __name__ == "__main__":
    # Test the database utilities
    print("Testing DuckDB utilities...")
    init_db()
    get_db_info()
    compute_metrics()
