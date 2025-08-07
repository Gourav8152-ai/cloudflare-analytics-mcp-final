from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel
import duckdb
from datetime import datetime, timedelta
import os
from typing import Any, Dict, List, Optional, Union
import json

# Define the path to your DuckDB file
DB_PATH = os.getenv("DB_PATH", "cloudflare_logs.duckdb")

app = FastAPI(
    title="Cloudflare Worker Analytics MCP Server",
    description="An MCP-compatible FastAPI server to query and analyze Cloudflare Worker logs from a DuckDB database.",
    version="1.0.0"
)

# MCP Protocol Models
class MCPRequest(BaseModel):
    jsonrpc: str = "2.0"
    id: Union[str, int, None] = None
    method: str
    params: Optional[Dict[str, Any]] = None

class MCPResponse(BaseModel):
    jsonrpc: str = "2.0"
    id: Union[str, int, None] = None
    result: Optional[Any] = None
    error: Optional[Dict[str, Any]] = None

class MCPError(BaseModel):
    code: int
    message: str
    data: Optional[Any] = None

# Request body formats for your existing logic
class DateRangeQuery(BaseModel):
    query: str
    start_date: str
    end_date: str

# Helper functions (keeping your existing ones)
def get_db_connection():
    """Connects to the DuckDB database or raises an error if the file doesn't exist."""
    if not os.path.exists(DB_PATH):
        raise HTTPException(
            status_code=404,
            detail=f"Database file '{DB_PATH}' not found. Please run your data ingestion script first."
        )
    return duckdb.connect(DB_PATH)

def parse_date_range(start_date_str: str, end_date_str: str):
    """Parses date strings into full datetime formats for querying."""
    try:
        if len(start_date_str) == 10:
            start_date_str += " 00:00:00"
        if len(end_date_str) == 10:
            end_date_str += " 23:59:59"
            
        datetime.strptime(start_date_str, "%Y-%m-%d %H:%M:%S")
        datetime.strptime(end_date_str, "%Y-%m-%d %H:%M:%S")

        return start_date_str, end_date_str
    except ValueError as e:
        raise Exception(f"Invalid date format. Use 'YYYY-MM-DD' or 'YYYY-MM-DD HH:MM:SS'. Error: {str(e)}")

# Core analytics functions (refactored from your existing endpoints)
def get_error_summary_by_date_range(start_date: str, end_date: str):
    """Get error summary for a date range"""
    conn = None
    try:
        conn = get_db_connection()
        start_date_str, end_date_str = parse_date_range(start_date, end_date)

        query = """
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
            raise Exception("No data found in the specified range")

        return {
            "result": f"There were {total_errors} errors out of {total_requests} requests between {start_date} and {end_date}. Success rate was {success_rate:.2f}%.",
            "query_range": {
                "start_date": start_date,
                "end_date": end_date
            },
            "total_errors": int(total_errors),
            "total_requests": int(total_requests),
            "success_rate_percent": round(success_rate, 2),
            "actual_data_range": {
                "start": str(actual_start) if actual_start else None,
                "end": str(actual_end) if actual_end else None
            }
        }
    finally:
        if conn:
            conn.close()

def get_performance_by_date_range(start_date: str, end_date: str):
    """Get performance metrics for a date range"""
    conn = None
    try:
        conn = get_db_connection()
        start_date_str, end_date_str = parse_date_range(start_date, end_date)

        query = """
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
            raise Exception("No data found in the specified range")

        total_records, total_requests, total_errors, min_p50, max_p50, avg_p50, min_p99, max_p99, avg_p99, period_start, period_end = result
        
        success_rate = (100.0 * (total_requests - total_errors) / total_requests) if total_requests > 0 else 100.0

        return {
            "query_range": {
                "start_date": start_date,
                "end_date": end_date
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
    finally:
        if conn:
            conn.close()

# MCP Protocol Endpoints
@app.post("/")
async def mcp_handler(request: Request):
    """Main MCP endpoint that handles all MCP requests"""
    try:
        body = await request.json()
        mcp_request = MCPRequest(**body)
        
        if mcp_request.method == "tools/list":
            return handle_tools_list(mcp_request)
        elif mcp_request.method == "tools/call":
            return await handle_tools_call(mcp_request)
        else:
            return MCPResponse(
                id=mcp_request.id,
                error=MCPError(
                    code=-32601,
                    message=f"Method not found: {mcp_request.method}"
                ).__dict__
            ).__dict__
            
    except Exception as e:
        return MCPResponse(
            id=getattr(mcp_request, 'id', None) if 'mcp_request' in locals() else None,
            error=MCPError(
                code=-32603,
                message=f"Internal error: {str(e)}"
            ).__dict__
        ).__dict__

def handle_tools_list(request: MCPRequest) -> Dict[str, Any]:
    """Handle tools/list requests"""
    tools = [
        {
            "name": "get_error_summary_by_date_range",
            "description": "Analyzes the success rate and total errors for Cloudflare Workers within a specified date range. Provides total requests, errors, and success rate.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "start_date": {
                        "type": "string",
                        "description": "The start date for the query, in YYYY-MM-DD or YYYY-MM-DD HH:MM:SS format."
                    },
                    "end_date": {
                        "type": "string",
                        "description": "The end date for the query, in YYYY-MM-DD or YYYY-MM-DD HH:MM:SS format."
                    }
                },
                "required": ["start_date", "end_date"]
            }
        },
        {
            "name": "get_performance_by_date_range",
            "description": "Retrieves performance metrics like average, min, and max CPU times (p50 and p99) for a specified date range. Also includes total requests and success rate.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "start_date": {
                        "type": "string",
                        "description": "The start date for the query, in YYYY-MM-DD or YYYY-MM-DD HH:MM:SS format."
                    },
                    "end_date": {
                        "type": "string",
                        "description": "The end date for the query, in YYYY-MM-DD or YYYY-MM-DD HH:MM:SS format."
                    }
                },
                "required": ["start_date", "end_date"]
            }
        }
    ]
    
    return MCPResponse(
        id=request.id,
        result={"tools": tools}
    ).__dict__

async def handle_tools_call(request: MCPRequest) -> Dict[str, Any]:
    """Handle tools/call requests"""
    try:
        if not request.params:
            raise Exception("Missing parameters")
            
        tool_name = request.params.get("name")
        arguments = request.params.get("arguments", {})
        
        if tool_name == "get_error_summary_by_date_range":
            result = get_error_summary_by_date_range(
                arguments["start_date"],
                arguments["end_date"]
            )
        elif tool_name == "get_performance_by_date_range":
            result = get_performance_by_date_range(
                arguments["start_date"],
                arguments["end_date"]
            )
        else:
            raise Exception(f"Unknown tool: {tool_name}")
            
        return MCPResponse(
            id=request.id,
            result={
                "content": [
                    {
                        "type": "text",
                        "text": json.dumps(result, indent=2)
                    }
                ]
            }
        ).__dict__
        
    except Exception as e:
        return MCPResponse(
            id=request.id,
            error=MCPError(
                code=-32603,
                message=str(e)
            ).__dict__
        ).__dict__

# Keep your existing endpoints for direct API access
@app.get("/db/inspect")
def inspect_database():
    """Inspect the database structure to see what tables and columns exist"""
    conn = None
    try:
        conn = get_db_connection()
        
        tables = conn.execute("SHOW TABLES").fetchall()
        table_info = {}
        
        for table in tables:
            table_name = table[0]
            columns = conn.execute(f"DESCRIBE {table_name}").fetchall()
            row_count = conn.execute(f"SELECT COUNT(*) FROM {table_name}").fetchone()[0]
            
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

@app.get("/health")
def health_check():
    return {"status": "healthy", "timestamp": datetime.utcnow().isoformat()}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8)
