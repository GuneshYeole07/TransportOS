from logging.config import fileConfig
from alembic import context
from sqlalchemy import engine_from_config, pool
from geoalchemy2 import alembic_helpers
from app.core.config import get_settings
from app.core.db import Base
import app.models  # noqa: F401

config = context.config
config.set_main_option("sqlalchemy.url", get_settings().database_url)
if config.config_file_name is not None:
    fileConfig(config.config_file_name)
target_metadata = Base.metadata


def include_object(obj, name, type_, reflected, compare_to):
    if type_ == "table" and reflected and compare_to is None:
        return False  # ignore PostGIS / tiger tables we don't own
    return alembic_helpers.include_object(obj, name, type_, reflected, compare_to)


def _configure(**kw):
    context.configure(target_metadata=target_metadata, include_object=include_object,
                      process_revision_directives=alembic_helpers.writer, render_item=alembic_helpers.render_item, **kw)


if context.is_offline_mode():
    _configure(url=config.get_main_option("sqlalchemy.url"), literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    connectable = engine_from_config(config.get_section(config.config_ini_section, {}), prefix="sqlalchemy.",
                                     poolclass=pool.NullPool)
    with connectable.connect() as connection:
        _configure(connection=connection)
        with context.begin_transaction():
            context.run_migrations()
