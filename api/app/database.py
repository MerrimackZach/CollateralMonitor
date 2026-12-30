from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.settings import database_url, load_env_file

load_env_file()  # the repo's .env, for commands run on your Mac; the container gets DATABASE_URL directly
DATABASE_URL = database_url()  # no default password: see docs/security_plan.md

engine = create_engine(DATABASE_URL)
SessionLocal = sessionmaker(bind=engine)


class Base(DeclarativeBase):
    """Every model inherits from this so SQLAlchemy can track them."""
