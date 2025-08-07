from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel
import duckdb
from datetime import datetime, timedelta
import os
import json

# Define the path to your new DuckDB file, reading it from an environment variable.
# This makes it work both locally and on Render.
DB_PATH = os.getenv("DB_PATH", os.path.join("miletech", "cloudflare_logs.duckdb"))

app = FastAPI(
    title="Cloudflare Worker Analytics API",
    description="A FastAPI server to query and analyze Cloudflare Worker logs from a DuckDB database.",
    version="1.0.0"
)

# Request body formats
class DateRangeQuery(BaseModel):
    query: str
    start_date: str  # Format: "2024-01-15" or "2024-01-15 10:30:00"
    end_date: str    # Format: "2024-01-15" or "2024-01-15 18:45:00"

# Helper function to get a database connection
def get_db_connection():
    """Connects to the DuckDB database or raises an error if the file doesn't exist."""
    if not os.path.exists(DB_PATH):
        raise HTTPException(
            status_code=404,
            detail=f"Database file '{DB_PATH}' not found. Please run your data ingestion script first."
        )
    return duckdb.connect(DB_PATH)

# Helper function to parse and validate date strings
def parse_date_range(start_date_str: str, end_date_str: str):
    """Parses date strings into full datetime formats for querying."""
    try:
        # Handle different date formats
        if len(start_date_str) == 10:  # "YYYY-MM-DD"
            start_date_str += " 00:00:00"
        if len(end_date_str) == 10:    # "YYYY-MM-DD"
            end_date_str += " 23:59:59"
            
        # Validate date format by trying to parse
        datetime.strptime(start_date_str, "%Y-%m-%d %H:%M:%S")
        datetime.strptime(end_date_str, "%Y-%m-%d %H:%M:%S")

        return start_date_str, end_date_str
    except ValueError as e:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid date format. Use 'YYYY-MM-DD' or 'YYYY-MM-DD HH:MM:SS'. Error: {str(e)}"
        )

# --- Endpoints for Database Inspection ---

@app.get("/db/inspect")
def inspect_database():
    """Inspect the database structure to see what tables and columns exist"""
    conn = None
    try:
        conn = get_db_connection()
        
        # Get all tables
        tables = conn.execute("SHOW TABLES").fetchall()
        table_info = {}
        
        for table in tables:
            table_name = table[0]
            # Get columns for each table
            columns = conn.execute(f"DESCRIBE {table_name}").fetchall()
            
            # Get row count
            row_count = conn.execute(f"SELECT COUNT(*) FROM {table_name}").fetchone()[0]
            
            # Get sample data only if there are rows
            sample_data = []
            if row_count > 0:
                sample_data = conn.execute(f"SELECT * FROM {table_name} LIMIT 3").fetchall()
            
            table_info[table_name] = {
                "columns": [{"name": col[0], "type": col[1]} for col in columns],
                "row_count": row_count,
                "sample_data": sample_data
            }
        
        return {
            "database_path": DB_PATH,
            "tables": table_info
        }
    except HTTPException as e:
        raise e
    except Exception as e:
        return {"error": str(e)}
    finally:
        if conn:
            conn.close()

# --- Endpoints for Analytics Queries ---

@app.post("/mcp/query-range")
def query_error_summary_range(data: DateRangeQuery):
    """
    Query for a summary of errors within a custom date range.
    Adapted to use the 'errors' column from the new schema.
    """
    conn = None
    try:
        conn = get_db_connection()
        start_date_str, end_date_str = parse_date_range(data.start_date, data.end_date)

        # Build the query to sum up the error counts and requests
        query = f"""
            SELECT 
                COALESCE(SUM(errors), 0) as total_errors,
                COALESCE(SUM(requests), 0) as total_requests,
                MIN(timestamp) as actual_start,
                MAX(timestamp) as actual_end
            FROM worker_logs
            WHERE timestamp BETWEEN ? AND ?
        """
        
        result = conn.execute(query, (start_date_str, end_date_str)).fetchone()
        
        if result and result[1] > 0:
            total_errors, total_requests, actual_start, actual_end = result
            success_rate = 100.0 * (total_requests - total_errors) / total_requests if total_requests > 0 else 100.0
        else:
            raise HTTPException(status_code=404, detail="No data found in the specified range")

        return {
            "result": f"There were {total_errors} errors out of {total_requests} requests between {data.start_date} and {data.end_date}. Success rate was {success_rate:.2f}%.",
            "query_range": {
                "start_date": data.start_date,
                "end_date": data.end_date
            },
            "total_errors": int(total_errors),
            "total_requests": int(total_requests),
            "success_rate_percent": round(success_rate, 2),
            "actual_data_range": {
                "start": str(actual_start) if actual_start else None,
                "end": str(actual_end) if actual_end else None
            }
        }
    except HTTPException as e:
        raise e
    except duckdb.Error as db_error:
        raise HTTPException(status_code=500, detail=f"Database error: {str(db_error)}")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Unexpected error: {str(e)}")
    finally:
        if conn:
            conn.close()

@app.post("/mcp/query-performance")
def query_performance_range(data: DateRangeQuery):
    """
    Get performance metrics (CPU times, success rates) for a date range.
    Adapted to use the 'cpu_time_p50', 'cpu_time_p99' and 'requests' columns.
    """
    conn = None
    try:
        conn = get_db_connection()
        start_date_str, end_date_str = parse_date_range(data.start_date, data.end_date)

        # Build performance query with min/max/avg for CPU times
        query = f"""
            SELECT 
                COUNT(*) as total_records,
                COALESCE(SUM(requests), 0) as total_requests,
                COALESCE(SUM(errors), 0) as total_errors,
                COALESCE(MIN(cpu_time_p50), 0) as min_cpu_p50,
                COALESCE(MAX(cpu_time_p50), 0) as max_cpu_p50,
                COALESCE(AVG(cpu_time_p50), 0) as avg_cpu_p50,
                COALESCE(MIN(cpu_time_p99), 0) as min_cpu_p99,
                COALESCE(MAX(cpu_time_p99), 0) as max_cpu_p99,
                COALESCE(AVG(cpu_time_p99), 0) as avg_cpu_p99,
                MIN(timestamp) as period_start,
                MAX(timestamp) as period_end
            FROM worker_logs
            WHERE timestamp BETWEEN ? AND ?
        """
        
        result = conn.execute(query, (start_date_str, end_date_str)).fetchone()
        
        if not result or result[1] == 0:
            raise HTTPException(status_code=404, detail="No data found in the specified range")

        total_records, total_requests, total_errors, min_p50, max_p50, avg_p50, min_p99, max_p99, avg_p99, period_start, period_end = result
        
        success_rate = (100.0 * (total_requests - total_errors) / total_requests) if total_requests > 0 else 100.0

        response_data = {
            "query_range": {
                "start_date": data.start_date,
                "end_date": data.end_date
            },
            "total_records": int(total_records),
            "total_requests": int(total_requests),
            "total_errors": int(total_errors),
            "success_rate_percent": round(success_rate, 2),
            "cpu_time_p50_ms": {
                "average": round(avg_p50, 2),
                "minimum": round(min_p50, 2), 
                "maximum": round(max_p50, 2)
            },
            "cpu_time_p99_ms": {
                "average": round(avg_p99, 2),
                "minimum": round(min_p99, 2),
                "maximum": round(max_p99, 2)
            },
            "period_start": str(period_start) if period_start else None,
            "period_end": str(period_end) if period_end else None
        }
        
        return response_data
    except HTTPException as e:
        raise e
    except duckdb.Error as db_error:
        raise HTTPException(status_code=500, detail=f"Database error: {str(db_error)}")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Unexpected error: {str(e)}")
    finally:
        if conn:
            conn.close()

@app.post("/mcp/query-summary")
def query_summary_range(data: DateRangeQuery):
    """
    Get a comprehensive summary including errors, performance, and status metrics.
    Adapted to use the new schema.
    """
    conn = None
    try:
        conn = get_db_connection()
        start_date_str, end_date_str = parse_date_range(data.start_date, data.end_date)
        
        # Get comprehensive summary
        query = f"""
            SELECT 
                COUNT(*) as total_entries,
                COALESCE(SUM(requests), 0) as total_requests,
                COALESCE(SUM(errors), 0) as total_errors,
                COALESCE(AVG(cpu_time_p50), 0) as avg_cpu_p50,
                COALESCE(AVG(cpu_time_p99), 0) as avg_cpu_p99,
                COUNT(*) FILTER (WHERE status LIKE '2%%') AS status_2xx,
                COUNT(*) FILTER (WHERE status LIKE '3%%') AS status_3xx,
                COUNT(*) FILTER (WHERE status LIKE '4%%') AS status_4xx,
                COUNT(*) FILTER (WHERE status LIKE '5%%') AS status_5xx,
                MIN(timestamp) as period_start,
                MAX(timestamp) as period_end
            FROM worker_logs
            WHERE timestamp BETWEEN ? AND ?
        """

        result = conn.execute(query, (start_date_str, end_date_str)).fetchone()
        
        if not result or result[1] == 0:
            return {
                "message": f"No data found between {data.start_date} and {data.end_date}",
                "total_records": 0
            }

        (
            total_records, total_requests, total_errors, avg_cpu_p50, avg_cpu_p99, 
            s2xx, s3xx, s4xx, s5xx, period_start, period_end
        ) = result
        
        success_requests = s2xx + s3xx
        error_requests = s4xx + s5xx
        
        response = {
            "summary": f"From {data.start_date} to {data.end_date}: {total_records} log entries, {total_requests:,} total requests, {success_requests:,} successful, {error_requests:,} errors",
            "query_range": {
                "start_date": data.start_date,
                "end_date": data.end_date,
                "period_start": str(period_start) if period_start else None,
                "period_end": str(period_end) if period_end else None
            },
            "overview": {
                "total_log_entries": int(total_records),
                "total_requests": int(total_requests),
                "successful_requests": int(success_requests),
                "error_requests": int(error_requests),
                "calculated_success_rate_percent": round((success_requests / total_requests * 100), 2) if total_requests > 0 else 0
            },
            "performance_metrics": {
                "average_cpu_p50_ms": round(avg_cpu_p50, 2),
                "average_cpu_p99_ms": round(avg_cpu_p99, 2)
            },
            "status_breakdown": {
                "2xx_success": int(s2xx),
                "3xx_redirect": int(s3xx), 
                "4xx_client_error": int(s4xx),
                "5xx_server_error": int(s5xx)
            }
        }
        
        return response
    except HTTPException as e:
        raise e
    except duckdb.Error as db_error:
        raise HTTPException(status_code=500, detail=f"Database error: {str(db_error)}")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Unexpected error: {str(e)}")
    finally:
        if conn:
            conn.close()

# Health check endpoint
@app.get("/health")
def health_check():
    return {"status": "healthy", "timestamp": datetime.utcnow().isoformat()}

# MCP Protocol Handler
@app.post("/")
async def handle_mcp_request(request: Request):
    """Handle MCP protocol requests"""
    try:
        body = await request.json()
        method = body.get("method")
        params = body.get("params", {})
        request_id = body.get("id")
        
        if method == "tools/call":
            tool_name = params.get("name")
            arguments = params.get("arguments", {})
            
            if tool_name == "get_error_summary_by_date_range":
                # Map to existing endpoint
                data = DateRangeQuery(
                    query="error_summary",
                    start_date=arguments["start_date"],
                    end_date=arguments["end_date"]
                )
                result = query_error_summary_range(data)
                
                return {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "result": {
                        "content": [
                            {
                                "type": "text",
                                "text": f"Error Summary ({arguments['start_date']} to {arguments['end_date']}):\n"
                                       f"Total Requests: {result['total_requests']:,}\n"
                                       f"Total Errors: {result['total_errors']:,}\n"
                                       f"Success Rate: {result['success_rate_percent']:.2f}%"
                            }
                        ]
                    }
                }
                
            elif tool_name == "get_performance_by_date_range":
                # Map to existing endpoint  
                data = DateRangeQuery(
                    query="performance",
                    start_date=arguments["start_date"],
                    end_date=arguments["end_date"]
                )
                result = query_performance_range(data)
                
                return {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "result": {
                        "content": [
                            {
                                "type": "text",
                                "text": f"Performance Metrics ({arguments['start_date']} to {arguments['end_date']}):\n"
                                       f"Total Requests: {result['total_requests']:,}\n"
                                       f"Success Rate: {result['success_rate_percent']:.2f}%\n"
                                       f"CPU Time P50: {result['cpu_time_p50_ms']['average']:.2f}ms (min: {result['cpu_time_p50_ms']['minimum']:.2f}ms, max: {result['cpu_time_p50_ms']['maximum']:.2f}ms)\n"
                                       f"CPU Time P99: {result['cpu_time_p99_ms']['average']:.2f}ms (min: {result['cpu_time_p99_ms']['minimum']:.2f}ms, max: {result['cpu_time_p99_ms']['maximum']:.2f}ms)"
                            }
                        ]
                    }
                }
            else:
                return {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "error": {"code": -32601, "message": f"Unknown tool: {tool_name}"}
                }
        else:
            return {
                "jsonrpc": "2.0", 
                "id": request_id,
                "error": {"code": -32601, "message": f"Method not supported: {method}"}
            }
            
    except Exception as e:
        return {
            "jsonrpc": "2.0",
            "id": request_id if 'request_id' in locals() else None,
            "error": {"code": -32603, "message": f"Internal error: {str(e)}"}
        }

if __name__ == "__main__":
    import uvicorn
    # You may want to call init_db from your script here to ensure the table exists
    # but it is generally better to run the data ingestion script separately.
    port = int(os.getenv("PORT", 8000))
    uvicorn.run(app, host="0.0.0.0", port=port)
