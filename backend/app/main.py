from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import api_router
from app.config import settings
from app.db import Base, engine, SessionLocal
from app.models import User  # noqa: F401 - ensure models are loaded


def _run_migrations(engine):
    """Add new columns to existing tables if they don't exist (SQLite compatible)."""
    from sqlalchemy import inspect, text
    insp = inspect(engine)

    migrations = [
        ("reports", "prompt", "TEXT"),
        ("reports", "ai_content", "JSON"),
        ("reports", "progress_step", "TEXT"),
        ("templates", "style_analysis", "JSON"),
        ("templates", "template_blueprint", "JSON"),
        ("templates", "template_skill", "TEXT"),
        ("templates", "layout_map", "JSON"),
        ("reports", "skip_cache", "BOOLEAN DEFAULT 0"),
    ]

    with engine.connect() as conn:
        for table, column, col_type in migrations:
            if table in insp.get_table_names():
                existing = [c["name"] for c in insp.get_columns(table)]
                if column not in existing:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {col_type}"))
                    conn.commit()

        # One-time data migrations (tracked by flag file to run only once)
        _one_time_data_migrations(conn, insp)


def _one_time_data_migrations(conn, insp):
    """Run data migrations that should only execute once."""
    from pathlib import Path
    flag_dir = Path(__file__).resolve().parent.parent / ".migration_flags"
    flag_dir.mkdir(exist_ok=True)

    # v2: Clear stale template_skill generated with broken paragraph extraction
    flag = flag_dir / "skill_v2_clear"
    if not flag.exists() and "templates" in insp.get_table_names():
        existing = [c["name"] for c in insp.get_columns("templates")]
        if "template_skill" in existing:
            from sqlalchemy import text
            conn.execute(text("UPDATE templates SET template_skill = NULL"))
            conn.commit()
        flag.touch()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    Base.metadata.create_all(bind=engine)
    _run_migrations(engine)
    db = SessionLocal()
    try:
        if not db.query(User).filter(User.id == settings.DEFAULT_USER_ID).first():
            db.add(User(id=settings.DEFAULT_USER_ID, email="admin@example.com", name="Default User"))
            db.commit()
    finally:
        db.close()
    yield
    # Shutdown (nothing to do)


app = FastAPI(title=settings.APP_NAME, debug=settings.DEBUG, lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router)


@app.get("/health")
async def health():
    return {"status": "ok"}
