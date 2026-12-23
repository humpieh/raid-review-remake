"""Read-only: is anything importing on the hosted site? Prints "BUSY <n>" (never the address)."""
import os

from sqlalchemy import text

from app import store

store.use_database(os.environ["RR_DB"])
with store.engine.connect() as c:
    print("BUSY", c.execute(text(
        "SELECT count(*) FROM public.app_jobs WHERE status IN ('queued', 'running')")).scalar())
    print("PULLS", c.execute(text(
        "SELECT count(*) FROM guild_skitsamma.improve_analyses WHERE status = 'running' "
        "AND updated_at > now() - interval '420 seconds'")).scalar())
