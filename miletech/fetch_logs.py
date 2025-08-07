import requests
import datetime
import json
from config import CLOUDFLARE_API_TOKEN, ACCOUNT_ID, WORKER_NAME
from duckdb_utils import init_db, insert_logs, compute_metrics

def build_graphql_query():
    now = datetime.datetime.utcnow()
    # 24 hours 
    # cloudfareapi uses ISO 8601 format with 'Z' for UTC (india is utc+5:30)
    since = (now - datetime.timedelta(hours=24)).isoformat() + "Z"
    until = now.isoformat() + "Z"

    return f"""
    {{
      viewer {{
        accounts(filter: {{ accountTag: "{ACCOUNT_ID}" }}) {{
          workersInvocationsAdaptive(
            limit: 1000,
            filter: {{
              datetime_geq: "{since}",
              datetime_leq: "{until}",
              scriptName: "{WORKER_NAME}"
            }}
          ) {{
            dimensions {{
              datetime
              scriptName
              status
            }}
            sum {{
              requests
              errors
              subrequests
            }}
            quantiles {{
              cpuTimeP50
              cpuTimeP99
            }}
          }}
        }}
      }}
    }}
    """

def fetch_graphql_data():
    url = "https://api.cloudflare.com/client/v4/graphql"
    query = build_graphql_query()
    headers = {
        "Authorization": f"Bearer {CLOUDFLARE_API_TOKEN}",
        "Content-Type": "application/json"
    }

    print("\n→ Fetching logs from Cloudflare GraphQL...")
    
    try:
        response = requests.post(url, headers=headers, json={"query": query})
        response.raise_for_status()  # Raise an exception for bad status codes
        
        data = response.json()
        
        # Debug output
        print(f"Response status: {response.status_code}")
        print("Raw response structure:", json.dumps(data, indent=2)[:500] + "..." if len(json.dumps(data)) > 500 else json.dumps(data, indent=2))
        
        if "errors" in data and data["errors"]:
            print("GraphQL errors:", data["errors"])
            return None
        
        print("GraphQL errors: None")
        return data["data"]
        
    except requests.RequestException as e:
        print(f"✗ Request failed: {e}")
        return None
    except json.JSONDecodeError as e:
        print(f"✗ Response was not valid JSON: {e}")
        print(f"Raw response: {response.text[:200]}...")
        return None

def parse_logs(graphql_data):
    try:
        if not graphql_data or "viewer" not in graphql_data:
            print(" Invalid GraphQL data structure")
            return []
            
        accounts = graphql_data["viewer"]["accounts"]
        if not accounts:
            print(" No accounts found in response")
            return []
            
        entries = accounts[0]["workersInvocationsAdaptive"]
        if not entries:
            print(" No worker invocation data found")
            return []
            
        print(f"Found {len(entries)} log entries")
        logs = []

        for entry in entries:
            try:
                dt = entry["dimensions"]["datetime"]
                script = entry["dimensions"]["scriptName"]
                status = entry["dimensions"]["status"]
                s = entry["sum"]
                q = entry["quantiles"]
                
                logs.append({
                    "timestamp": dt,
                    "script_name": script,
                    "status": status,
                    "requests": s.get("requests", 0),
                    "errors": s.get("errors", 0),
                    "subrequests": s.get("subrequests", 0),
                    "cpu_time_p50": q.get("cpuTimeP50", 0),
                    "cpu_time_p99": q.get("cpuTimeP99", 0)
                })
            except KeyError as e:
                print(f"Warning: Missing field in entry: {e}")
                continue
                
        print(f"Successfully parsed {len(logs)} log entries")
        return logs

    except Exception as e:
        print(f"✗ Error parsing logs: {e}")
        return []

def main():
    print("=== Cloudflare Worker Log Fetcher (GraphQL) ===")

    # Step 1: Initialize DB
    try:
        init_db()
        print(" Initialized DB")
    except Exception as e:
        print(f" Failed to initialize DB: {e}")
        return

    # Step 2: Fetch Logs
    graphql_data = fetch_graphql_data()
    if not graphql_data:
        print(" Failed to fetch valid analytics data from Cloudflare.")
        return

    # Step 3: Parse Logs
    logs = parse_logs(graphql_data)
    if not logs:
        print(" No valid logs parsed")
        return

    # Step 4: Insert into DuckDB
    try:
        insert_logs(logs)
        print(f" {len(logs)} logs inserted into database")
    except Exception as e:
        print(f" Failed to insert logs: {e}")
        return

    # Step 5: Compute Metrics
    try:
        compute_metrics()
        print(" Metrics computed")
    except Exception as e:
        print(f" Failed to compute metrics: {e}")

if __name__ == "__main__":
    main()