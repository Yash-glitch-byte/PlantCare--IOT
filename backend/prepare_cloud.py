"""Deployment preflight: require Supabase and keep app tables private to the SQL backend."""
import os
from sqlalchemy import text
from sqlalchemy.engine import make_url

url = make_url(os.environ["DATABASE_URL"])
if url.get_backend_name() != "postgresql" or not (url.host or "").endswith(".pooler.supabase.com") or url.port != 5432:
    raise SystemExit("Set DATABASE_URL to the Supabase session pooler URI (port 5432).")
if url.query.get("sslmode", os.getenv("PGSSLMODE")) not in ("require", "verify-ca", "verify-full"):
    raise SystemExit("TLS required for the database connection.")
from app import engine
with engine.begin() as conn:
    for table in ("settings", "latest", "history", "watering"):
        conn.execute(text(f'ALTER TABLE public."{table}" ENABLE ROW LEVEL SECURITY'))
        conn.execute(text(f'REVOKE ALL ON TABLE public."{table}" FROM PUBLIC, anon, authenticated'))
print("Cloud preflight complete: app tables initialized and protected from anonymous Data API access.")
