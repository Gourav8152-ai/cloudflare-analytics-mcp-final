# Cloudflare Analytics MCP Server

A FastAPI server that provides MCP (Model Context Protocol) tools for analyzing Cloudflare Worker logs stored in DuckDB.

## Features

- **Error Summary**: Get error counts and success rates for date ranges
- **Performance Metrics**: Analyze CPU times (P50, P99) and performance data  
- **MCP Compatible**: Works with Claude Code and other MCP clients

## Local Development

1. **Install dependencies**:
   ```bash
   pip install -r requirements.txt
   ```

2. **Configure Cloudflare details** (for data fetching):
   Edit `miletech/config.py` with your Cloudflare credentials:
   ```python
   CLOUDFLARE_API_TOKEN = "your_token"
   ACCOUNT_ID = "your_account_id"  
   WORKER_NAME = "your_worker_name"
   ```

3. **Run the server**:
   ```bash
   python main.py
   # or
   uvicorn main:app --reload
   ```

## Deployment on Render

This app includes Render deployment configuration:
- `render.yaml` - Service configuration
- `Procfile` - Web process definition
- Optimized `requirements.txt`

## API Endpoints

- `GET /health` - Health check
- `GET /db/inspect` - Database inspection
- `POST /` - MCP protocol handler
- `POST /mcp/query-range` - Error analysis
- `POST /mcp/query-performance` - Performance metrics

## MCP Tools

1. `get_error_summary_by_date_range` - Analyze errors and success rates
2. `get_performance_by_date_range` - Get CPU performance metrics

## Database

DuckDB files are included for testing. Run `miletech/inspect_db.py` to view data.


