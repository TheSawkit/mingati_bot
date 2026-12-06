import sqlite3
from importlib import resources
from pathlib import Path

import pytest

from mingati.database import Database, DatabaseError, discover_migrations


def write_migrations(directory: Path, *scripts: str) -> Path:
    directory.mkdir(exist_ok=True)
    for index, sql in enumerate(scripts, start=1):
        (directory / f"{index:04d}_step.sql").write_text(sql)
    return directory


async def test_applies_migrations_in_order_and_tracks_version(
    tmp_path: Path, open_database
) -> None:
    migrations = write_migrations(
        tmp_path / "migrations",
        "CREATE TABLE a (id INTEGER PRIMARY KEY);",
        "ALTER TABLE a ADD COLUMN name TEXT;",
    )
    database = await open_database(migrations, "db/test.db")

    await database.execute("INSERT INTO a (name) VALUES (?)", ("billy",))

    assert await database.schema_version() == 2
    row = await database.fetch_one("SELECT name FROM a")
    assert row is not None and row["name"] == "billy"


async def test_reconnecting_only_applies_new_migrations(tmp_path: Path, open_database) -> None:
    migrations = write_migrations(tmp_path / "m", "CREATE TABLE a (id INTEGER);")
    first = await open_database(migrations)
    await first.close()

    write_migrations(migrations, "CREATE TABLE a (id INTEGER);", "CREATE TABLE b (id INTEGER);")
    second = await open_database(migrations)

    assert await second.schema_version() == 2


async def test_failed_migration_is_rolled_back(tmp_path: Path, open_database) -> None:
    migrations = write_migrations(
        tmp_path / "m", "CREATE TABLE a (id INTEGER); INSERT INTO missing VALUES (1);"
    )
    database = Database(tmp_path / "test.db", migrations)

    with pytest.raises(Exception, match="missing"):
        await database.connect()

    try:
        assert await database.schema_version() == 0
        assert await database.fetch_all("SELECT name FROM sqlite_master WHERE name = 'a'") == []
    finally:
        await database.close()


async def test_transaction_rolls_back_on_error(tmp_path: Path, open_database) -> None:
    migrations = write_migrations(tmp_path / "m", "CREATE TABLE a (id INTEGER);")
    database = await open_database(migrations)

    with pytest.raises(RuntimeError):
        async with database.transaction() as connection:
            await connection.execute("INSERT INTO a VALUES (1)")
            raise RuntimeError("boom")

    assert await database.fetch_all("SELECT * FROM a") == []


async def test_failed_commit_does_not_block_later_writes(
    tmp_path: Path, open_database, monkeypatch: pytest.MonkeyPatch
) -> None:
    migrations = write_migrations(tmp_path / "m", "CREATE TABLE a (id INTEGER);")
    database = await open_database(migrations)
    execute = database.connection.execute

    async def disk_full_on_commit(sql: str, *args: object) -> object:
        if sql == "COMMIT":
            monkeypatch.undo()
            raise sqlite3.OperationalError("database or disk is full")
        return await execute(sql, *args)

    monkeypatch.setattr(database.connection, "execute", disk_full_on_commit)
    with pytest.raises(sqlite3.OperationalError):
        await database.execute("INSERT INTO a VALUES (1)")

    await database.execute("INSERT INTO a VALUES (2)")

    assert [row["id"] for row in await database.fetch_all("SELECT id FROM a")] == [2]


async def test_foreign_keys_are_enforced(tmp_path: Path, open_database) -> None:
    migrations = write_migrations(
        tmp_path / "m",
        "CREATE TABLE p (id INTEGER PRIMARY KEY);"
        "CREATE TABLE c (p_id INTEGER NOT NULL REFERENCES p(id));",
    )
    database = await open_database(migrations)

    with pytest.raises(Exception, match="FOREIGN KEY"):
        await database.execute("INSERT INTO c VALUES (99)")


def test_gaps_in_migration_numbers_are_rejected(tmp_path: Path) -> None:
    directory = tmp_path / "m"
    directory.mkdir()
    (directory / "0001_a.sql").write_text("")
    (directory / "0003_c.sql").write_text("")

    with pytest.raises(DatabaseError):
        discover_migrations(directory)


def test_misnamed_migration_is_rejected_instead_of_skipped(tmp_path: Path) -> None:
    directory = write_migrations(tmp_path / "m", "")
    (directory / "0002_Add-Table.sql").write_text("CREATE TABLE forgotten (id INTEGER);")

    with pytest.raises(DatabaseError, match="0002_Add-Table"):
        discover_migrations(directory)


async def test_every_packaged_migration_is_applied(open_database) -> None:
    database = await open_database()

    packaged = discover_migrations(resources.files("mingati") / "migrations")
    assert packaged
    assert await database.schema_version() == len(packaged)


async def test_wal_uses_normal_synchronous_mode(tmp_path: Path, open_database) -> None:
    database = await open_database(write_migrations(tmp_path / "m"))

    assert (await database.fetch_one("PRAGMA journal_mode"))[0] == "wal"
    assert (await database.fetch_one("PRAGMA synchronous"))[0] == 1
