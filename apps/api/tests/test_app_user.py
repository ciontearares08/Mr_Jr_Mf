"""Tests for the app's database user (S4-36 follow-up 11).

Each test runs in a transaction that is rolled back, so the role it creates
never stays in the database.
"""

import base64
import uuid
from collections.abc import Iterator

import pytest
from sqlalchemy import Connection, text

from api.db.app_user import ensure_app_user, scram_sha256
from api.db.session import engine


@pytest.fixture
def connection() -> Iterator[Connection]:
    with engine.connect() as connection:
        transaction = connection.begin()
        try:
            yield connection
        finally:
            transaction.rollback()


@pytest.fixture
def name() -> str:
    return f"agri_app_test_{uuid.uuid4().hex[:8]}"


def can(connection: Connection, name: str, table: str, right: str) -> bool:
    return connection.scalar(
        text("SELECT has_table_privilege(:name, :table, :right)"),
        {"name": name, "table": table, "right": right},
    )


def test_the_user_can_read_and_write_rows(connection: Connection, name: str) -> None:
    ensure_app_user(connection, name, "a-test-password")

    for right in ("SELECT", "INSERT", "UPDATE", "DELETE"):
        assert can(connection, name, "fields", right)
    assert connection.scalar(
        text("SELECT has_sequence_privilege(:name, 'fields_id_seq', 'USAGE')"),
        {"name": name},
    )


def test_the_user_cannot_change_the_schema_or_other_users(
    connection: Connection, name: str
) -> None:
    ensure_app_user(connection, name, "a-test-password")

    role = connection.execute(
        text(
            "SELECT rolsuper, rolcreatedb, rolcreaterole, rolcanlogin "
            "FROM pg_roles WHERE rolname = :name"
        ),
        {"name": name},
    ).one()
    assert role == (False, False, False, True)
    assert not connection.scalar(
        text("SELECT has_schema_privilege(:name, 'public', 'CREATE')"),
        {"name": name},
    )
    assert not can(connection, name, "fields", "TRUNCATE")
    # Reads which migration ran, never changes it
    assert can(connection, name, "alembic_version", "SELECT")
    assert not can(connection, name, "alembic_version", "UPDATE")
    # Reads PostGIS's coordinate systems, never changes them
    assert can(connection, name, "spatial_ref_sys", "SELECT")
    for right in ("INSERT", "UPDATE", "DELETE"):
        assert not can(connection, name, "spatial_ref_sys", right)


def test_a_table_made_later_is_covered_too(connection: Connection, name: str) -> None:
    ensure_app_user(connection, name, "a-test-password")

    connection.execute(text("CREATE TABLE app_user_test_later (id serial)"))

    assert can(connection, name, "app_user_test_later", "INSERT")


def test_running_it_again_works(connection: Connection, name: str) -> None:
    ensure_app_user(connection, name, "first-password")
    ensure_app_user(connection, name, "second-password")

    assert can(connection, name, "fields", "INSERT")


def test_running_it_again_works_without_superuser(
    connection: Connection, name: str
) -> None:
    """On Cloud SQL, postgres has CREATEROLE but is not a superuser.

    Postgres 16+ refuses ALTER ROLE ... NOSUPERUSER from such a user, so the
    second deploy would fail. CI connects as a real superuser, so this test
    takes on a Cloud SQL like role for the run.
    """
    admin = f"{name}_admin"
    connection.execute(text(f'CREATE ROLE "{admin}" CREATEROLE CREATEDB'))
    # On Cloud SQL postgres owns the tables. Here a superuser owns them, so the
    # stand-in gets the owner's right to pass them on.
    connection.execute(text(f'GRANT CREATE ON SCHEMA public TO "{admin}"'))
    for kind in ("TABLES", "SEQUENCES"):
        connection.execute(
            text(
                f"GRANT ALL ON ALL {kind} IN SCHEMA public "
                f'TO "{admin}" WITH GRANT OPTION'
            )
        )
    connection.execute(text(f'SET LOCAL ROLE "{admin}"'))

    ensure_app_user(connection, name, "first-password")
    ensure_app_user(connection, name, "second-password")
    connection.execute(text("CREATE TABLE app_user_test_admin (id serial)"))

    assert can(connection, name, "app_user_test_admin", "INSERT")


def test_the_role_gets_a_scram_hash_not_the_password(
    connection: Connection, name: str
) -> None:
    ensure_app_user(connection, name, "a-test-password")

    stored = connection.scalar(
        text("SELECT rolpassword FROM pg_authid WHERE rolname = :name"),
        {"name": name},
    )
    assert stored.startswith("SCRAM-SHA-256$4096:")
    assert "a-test-password" not in stored


def test_scram_hash_matches_the_rfc_7677_example() -> None:
    """RFC 7677's example: password "pencil", this salt, 4096 rounds."""
    salt = base64.b64decode("W22ZaJ0SNY7soEsUEjb6gQ==")

    assert scram_sha256("pencil", salt) == (
        "SCRAM-SHA-256$4096:W22ZaJ0SNY7soEsUEjb6gQ=="
        "$WG5d8oPm3OtcPnkdi4Uo7BkeZkBFzpcXkuLmtbsT4qY="
        ":wfPLwcE6nTWhTAmQ7tl2KeoiWGPlZqQxSrmfPwDl2dU="
    )


@pytest.mark.parametrize(
    "bad", ["Agri", "agri-app", "agri app", "x; DROP TABLE fields", ""]
)
def test_a_name_that_is_not_plain_is_refused(connection: Connection, bad: str) -> None:
    with pytest.raises(ValueError, match="plain database user name"):
        ensure_app_user(connection, bad, "a-test-password")


def test_an_empty_password_is_refused(connection: Connection, name: str) -> None:
    with pytest.raises(ValueError, match="password"):
        ensure_app_user(connection, name, "")


def test_a_password_that_is_not_ascii_is_refused(
    connection: Connection, name: str
) -> None:
    with pytest.raises(ValueError, match="ASCII"):
        ensure_app_user(connection, name, "pässword")
