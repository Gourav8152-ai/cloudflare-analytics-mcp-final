import sys
import json
import requests
import os
import traceback
from typing import Any, Dict

# The URL points to your hosted FastAPI app
SERVER_URL = "https://internship-hvpn.onrender.com"

# The core script that acts as the proxy
def main():
    # Create log file in a location we can definitely write to
    log_path = os.path.join(os.path.expanduser("~"), "mcp_debug.log")

    try:
        with open(log_path, "w") as log_file:
            log_file.write("MCP client started\n")
            log_file.write(f"Log file location: {log_path}\n")
    except Exception:
        pass # Continue even if logging fails

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue

        try:
            try:
                with open(log_path, "a") as log_file:
                    log_file.write(f"Received: {line}\n")
            except:
                pass

            request = json.loads(line)
            method = request.get("method")

            try:
                with open(log_path, "a") as log_file:
                    log_file.write(f"Method: {method}\n")
            except:
                pass

            response_payload = {}

            if method == "initialize":
                response_payload = handle_initialize(request)
            elif method == "tools/list":
                response_payload = handle_tools_list(request)
            elif method == "tools/call":
                response_payload = handle_tools_call(request)
            elif method == "notifications/initialized":
                continue
            else:
                response_payload = {
                    "jsonrpc": "2.0",
                    "id": request.get("id"),
                    "error": {
                        "code": -32601,
                        "message": f"Method not found: {method}"
                    }
                }

            try:
                with open(log_path, "a") as log_file:
                    log_file.write(f"Sending response: {json.dumps(response_payload)}\n")
            except:
                pass

            print(json.dumps(response_payload))
            sys.stdout.flush()

        except json.JSONDecodeError as e:
            try:
                with open(log_path, "a") as log_file:
                    log_file.write(f"JSON decode error: {str(e)}\n")
            except:
                pass

            error_response = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {
                    "code": -32700,
                    "message": f"Parse error: {str(e)}"
                }
            }
            print(json.dumps(error_response))
            sys.stdout.flush()
        except Exception as e:
            try:
                with open(log_path, "a") as log_file:
                    log_file.write(f"Unexpected error: {str(e)}\n")
                    log_file.write(f"Traceback: {traceback.format_exc()}\n")
            except:
                pass

            error_response = {
                "jsonrpc": "2.0",
                "id": request.get("id") if 'request' in locals() else None,
                "error": {
                    "code": -32603,
                    "message": f"Internal error: {str(e)}"
                }
            }
            print(json.dumps(error_response))
            sys.stdout.flush()

def handle_initialize(request):
    """Handle MCP initialize request"""
    return {
        "jsonrpc": "2.0",
        "id": request.get("id"),
        "result": {
            "protocolVersion": "2025-06-18",
            "capabilities": {
                "tools": {}
            },
            "serverInfo": {
                "name": "cloudflare-analytics",
                "version": "1.0.0"
            }
        }
    }

def handle_tools_list(request):
    """Handle tools/list request"""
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

    return {
        "jsonrpc": "2.0",
        "id": request.get("id"),
        "result": {
            "tools": tools
        }
    }

def handle_tools_call(request):
    """Handle tools/call request"""
    try:
        url = f"{SERVER_URL}/"

        mcp_request = {
            "jsonrpc": "2.0",
            "id": request.get("id"),
            "method": "tools/call",
            "params": request["params"]
        }

        response = requests.post(url, json=mcp_request, timeout=30)
        response.raise_for_status()

        result = response.json()
        return result

    except requests.exceptions.RequestException as e:
        return {
            "jsonrpc": "2.0",
            "id": request.get("id"),
            "error": {"code": -32603, "message": f"HTTP request failed: {str(e)}"}
        }
    except Exception as e:
        return {
            "jsonrpc": "2.0",
            "id": request.get("id"),
            "error": {"code": -32603, "message": f"Tool call error: {str(e)}"}
        }

if __name__ == "__main__":
    main()