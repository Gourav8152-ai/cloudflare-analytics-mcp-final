from dotenv import load_dotenv
import os

load_dotenv()

CLOUDFLARE_API_TOKEN = os.getenv("CLOUDFLARE_API_TOKEN")
ACCOUNT_ID = os.getenv("ACCOUNT_ID")
WORKER_NAME = os.getenv("WORKER_NAME")
