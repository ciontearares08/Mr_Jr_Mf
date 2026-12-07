"""Create the database user that the app runs as on the cloud (S4-36 follow-up 11).

The site, the worker and the demo seed only need to read and write rows. They
used to connect as postgres, which can also drop tables, create extensions and
create users, so a bug or an injected query could do all of that. They now
connect as agri_app, which can only read, insert, update and delete rows. The
migrations keep postgres, because they change the tables.

The user is made with SQL, not with the Cloud SQL Admin API: a user made through
the API becomes a member of cloudsqlsuperuser, which is what we want to avoid.

deploy/gcp/deploy.sh runs this as a job right after the migrations, as postgres:
    DATABASE_URL=<postgres URL> APP_DB_PASSWORD=<password> python -m api.db.app_user
It is safe to run again: it sets the password and the rights each time.

On Cloud SQL, postgres is not a real superuser (only a member of
cloudsqlsuperuser). Since Postgres 16 such a user may not even name SUPERUSER,
REPLICATION or BYPASSRLS in ALTER ROLE, so the ALTER below leaves them out.
postgres could never give them anyway.
"""

import base64
import hashlib
import hmac
import os
import re
import sys

from psycopg import sql
from sqlalchemy import Connection, text

# The rights on every table, also on tables a later migration creates
TABLE_RIGHTS = "SELECT, INSERT, UPDATE, DELETE"
# nextval() on the id sequences
SEQUENCE_RIGHTS = "USAGE, SELECT"
# Tables in schema public that the app may read but never change: which
# migration ran, and PostGIS's list of coordinate systems (a changed row would
# make every ST_Transform wrong). Skipped where the table does not exist.
READ_ONLY_TABLES = ("alembic_version", "spatial_ref_sys")
# A plain lowercase name, so it is safe in SQL as an identifier
USER_NAME = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")
# Postgres's own default for SCRAM-SHA-256
SCRAM_ITERATIONS = 4096


def scram_sha256(password: str, salt: bytes | None = None) -> str:
    """The SCRAM-SHA-256 hash of a password, in the form Postgres stores.

    The role gets this hash, never the plain password. Postgres writes a
    statement that fails to its log (and Cloud SQL sends that log to Cloud
    Logging), so the plain password must never be in the statement. The
    password must be ASCII, like the hex one setup.sh makes: Postgres
    normalizes other characters (SASLprep) before hashing, and this does not.
    """
    salt = salt if salt is not None else os.urandom(16)
    salted = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, SCRAM_ITERATIONS)
    client_key = hmac.new(salted, b"Client Key", "sha256").digest()
    stored_key = hashlib.sha256(client_key).digest()
    server_key = hmac.new(salted, b"Server Key", "sha256").digest()

    def b64(data: bytes) -> str:
        return base64.b64encode(data).decode()

    return (
        f"SCRAM-SHA-256${SCRAM_ITERATIONS}:{b64(salt)}"
        f"${b64(stored_key)}:{b64(server_key)}"
    )


def ensure_app_user(connection: Connection, name: str, password: str) -> None:
    """Create or update the user `name` with only row rights in schema public.

    Run it as the user that owns the tables (postgres on the cloud): the
    default rights below cover the tables that user creates later.
    """
    if not USER_NAME.match(name):
        raise ValueError(f"Not a plain database user name: {name!r}")
    if not password:
        raise ValueError("The app user needs a password")
    if not password.isascii():
        # See scram_sha256: the hash would not match what Postgres expects
        raise ValueError("The app user's password must be ASCII")

    exists = connection.scalar(
        text("SELECT 1 FROM pg_roles WHERE rolname = :name"), {"name": name}
    )
    if exists:
        # Only what postgres on Cloud SQL may change (see the module docstring)
        template = "ALTER ROLE {} LOGIN PASSWORD {} NOCREATEDB NOCREATEROLE"
    else:
        template = (
            "CREATE ROLE {} LOGIN PASSWORD {} "
            "NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS"
        )
    # A password cannot be a bound parameter in CREATE/ALTER ROLE, so psycopg
    # quotes it as a literal: the hash, never the password itself
    statement = sql.SQL(template).format(
        sql.Identifier(name), sql.Literal(scram_sha256(password))
    )
    driver = connection.connection.driver_connection
    with driver.cursor() as cursor:
        cursor.execute(statement)

    user = sql.Identifier(name)
    for grant in (
        "GRANT USAGE ON SCHEMA public TO {}",
        f"GRANT {TABLE_RIGHTS} ON ALL TABLES IN SCHEMA public TO {{}}",
        f"GRANT {SEQUENCE_RIGHTS} ON ALL SEQUENCES IN SCHEMA public TO {{}}",
        # Tables and sequences that later migrations create
        f"ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT {TABLE_RIGHTS} ON TABLES TO {{}}",
        f"ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT {SEQUENCE_RIGHTS} ON SEQUENCES TO {{}}",
    ):
        with driver.cursor() as cursor:
            cursor.execute(sql.SQL(grant).format(user))

    # Tables the app may read but never change. The grant above covers every
    # table in the schema, so take the write rights away again here.
    for table in READ_ONLY_TABLES:
        found = connection.scalar(
            text("SELECT to_regclass(:table)"), {"table": f"public.{table}"}
        )
        if found:
            with driver.cursor() as cursor:
                cursor.execute(
                    sql.SQL("REVOKE INSERT, UPDATE, DELETE ON {} FROM {}").format(
                        sql.Identifier("public", table), user
                    )
                )


def main() -> int:
    # Imported here, so the tests can import ensure_app_user without the
    # module-level engine reading DATABASE_URL first
    from api.db.session import engine

    name = os.environ.get("APP_DB_USER", "agri_app")
    password = os.environ.get("APP_DB_PASSWORD", "")
    if not password:
        print("error: APP_DB_PASSWORD is not set", file=sys.stderr)
        return 1
    with engine.begin() as connection:
        ensure_app_user(connection, name, password)
    print(f"Database user {name} is ready")
    return 0


if __name__ == "__main__":
    sys.exit(main())
