"""Runs pg_races.py on a throwaway PostgreSQL. Needs Python 3.9 to 3.12: pip install pgserver "psycopg[binary]" """
import os, runpy, tempfile, pgserver
db = pgserver.get_server(tempfile.mkdtemp(prefix="su-", dir="/tmp"), cleanup_mode="delete"); os.environ["PG"] = db.get_uri()
print(db.psql("select version()").splitlines()[2].strip()[:45], "| fsync:", db.psql("show fsync").splitlines()[2].strip(), flush=True)
try: runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)), "pg_races.py"), run_name="__main__")
finally: db.cleanup()
