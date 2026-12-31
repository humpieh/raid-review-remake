"""Read-only: is anything importing or being analysed on the hosted site? Prints "BUSY <n>" and "PULLS <n>"
(never the address). scripts/deploy-hosted.ps1 runs it with RR_DB set."""
import os
import re

from sqlalchemy import text

from app import store

store.use_database(os.environ["RR_DB"])
with store.engine.connect() as c:
    print("BUSY", c.execute(text(
        "SELECT count(*) FROM public.app_jobs WHERE status IN ('queued', 'running')")).scalar())
    # Every guild's schema holds its own improve_analyses (app/store.py: schema_for), so each one is asked.
    schemas = [r[0] for r in c.execute(text(
        "SELECT n.nspname FROM pg_namespace n JOIN pg_class c ON c.relnamespace = n.oid "
        "WHERE n.nspname LIKE 'guild\\_%' AND c.relname = 'improve_analyses' AND c.relkind = 'r'"))]
    running = 0
    for schema in schemas:
        if not re.fullmatch(r"guild_[a-z0-9_]+", schema):
            continue
        running += c.execute(text(
            f'SELECT count(*) FROM "{schema}".improve_analyses WHERE status = \'running\' '
            "AND updated_at > now() - interval '420 seconds'")).scalar()
    print("PULLS", running)
