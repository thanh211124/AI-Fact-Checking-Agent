"""PostgreSQL run storage. Account ownership stays outside the report JSON."""
from functools import lru_cache

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert


runs = sa.Table(
    "runs", sa.MetaData(schema="factcheck"),
    sa.Column("seq", sa.BigInteger, sa.Identity(), primary_key=True),
    sa.Column("id", sa.Text, unique=True, nullable=False),
    sa.Column("data", sa.Text, nullable=False),
    sa.Column("owner_name", sa.Text),
)


@lru_cache(maxsize=1)
def engine_for(dsn):
    return sa.create_engine(dsn, pool_pre_ping=True, hide_parameters=True,
                            connect_args={"connect_timeout": 5})


def save(engine, run_id, data, owner=None):
    with engine.begin() as conn:
        # Serialize insert + retention even across multiple worker processes.
        conn.execute(sa.text("SELECT pg_advisory_xact_lock(49223041)"))
        values = {"id": run_id, "data": data}
        stale = sa.select(runs.c.seq)
        if owner:
            values["owner_name"] = owner
            stale = stale.where(runs.c.owner_name == owner)
        conn.execute(runs.insert().values(**values))
        stale = stale.order_by(runs.c.seq.desc()).offset(100)
        conn.execute(runs.delete().where(runs.c.seq.in_(stale)))


def _report_columns(viewer):
    # Installations from before the accounts migration have no owner_name column.
    account = runs.c.owner_name if viewer else sa.null().label("owner_name")
    return runs.c.data, account


def recent(engine, owner=None, *, viewer=None):
    query = sa.select(*_report_columns(viewer))
    if owner:
        query = query.where(runs.c.owner_name == owner)
    with engine.connect() as conn:
        return conn.execute(query.order_by(runs.c.seq.desc()).limit(100)).all()


def update(engine, run_id, transform, owner=None, *, viewer=None):
    with engine.begin() as conn:
        match = runs.c.id == run_id
        if owner:
            match = sa.and_(match, runs.c.owner_name == owner)
        row = conn.execute(sa.select(*_report_columns(viewer)).where(match).with_for_update()).first()
        if row is None:
            return None
        run = transform(row.data)
        conn.execute(runs.update().where(match).values(data=run.model_dump_json()))
        return run, row.owner_name


def import_history(conn, rows):
    # Never overwrite assessments already edited in PostgreSQL.
    for key, data in rows:
        conn.execute(insert(runs).values(id=key, data=data).on_conflict_do_nothing(
            index_elements=[runs.c.id]))
    existing = set(conn.scalars(sa.select(runs.c.id)))
    if any(key not in existing for key, _ in rows):
        raise ValueError("Incomplete history import")
