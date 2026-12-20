import re
from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool, text

config = context.config
if config.config_file_name is not None and not config.attributes.get("skip_logging_config"):
    fileConfig(config.config_file_name, disable_existing_loggers=False)

# A hosted deployment migrates one guild's schema at a time: app/db_setup.py names it here.
guild_schema = config.attributes.get("guild_schema")

# Use the app's database URL unless the caller (app startup) already set one.
from app.config import settings  # noqa: E402
if not guild_schema and not config.get_main_option("sqlalchemy.url"):
    from app import guilds  # noqa: E402
    url = settings.database_url or (guilds.current().db_url if guilds.current() else "")
    if not url:
        raise SystemExit("No database: set DATABASE_URL, or add a guild in the app first.")
    config.set_main_option("sqlalchemy.url", url)

# Import models so autogenerate can see them
from app.models import Base  # noqa: E402
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    if guild_schema:
        from app import store
        connectable = store.migration_engine()
    else:
        connectable = engine_from_config(
            config.get_section(config.config_ini_section, {}),
            prefix="sqlalchemy.",
            poolclass=pool.NullPool,
        )
    with connectable.connect() as connection:
        # Batch mode lets ALTER-style migrations work on SQLite (it copies the table); on PostgreSQL they are
        # plain ALTERs.
        options = {"render_as_batch": True}
        if guild_schema:
            if not re.fullmatch(r"guild_[a-z0-9_]+", guild_schema):
                raise SystemExit(f"Refusing to migrate a schema with such a name: {guild_schema!r}")
            # The migration scripts name tables without a schema. On a hosted deployment every one of them
            # means this guild's schema, and the version table lives there too. It takes two measures:
            # the translation below puts the schema in front of the tables and indexes a script creates, but
            # not in front of the ALTER TABLE statements its batch operations emit; so the connection also
            # stands inside the schema for this transaction alone (SET LOCAL), where a bare name means the same
            # table. Not for the session: the hosted database is reached through a pooler that hands its server
            # connections on to whoever connects next, and a search_path set for the session would stay with the
            # connection and hide the storage tables from them (app/store.py).
            connection = connection.execution_options(schema_translate_map={None: guild_schema})
            connection.execute(text(f'SET LOCAL search_path TO "{guild_schema}"'))   # opens the transaction
            options["version_table_schema"] = guild_schema
            options["include_name"] = lambda name, type_, parent_names: parent_names.get(
                "schema_name") in (None, guild_schema)
        context.configure(connection=connection, target_metadata=target_metadata, **options)
        with context.begin_transaction():
            context.run_migrations()
        if guild_schema:
            connection.commit()   # the transaction was open when Alembic found it: committing it is ours


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
