from sqlalchemy import make_url, text
from sqlalchemy.ext.asyncio import create_async_engine

from app.pg_db.config import Config
from fastapi import APIRouter

router = APIRouter()

database_url = make_url(Config.DATABASE_URL).set(drivername="postgresql+asyncpg")
engine = create_async_engine(database_url, echo=True)

@router.get("/pg_db_connect")
async def init_db():
    async with engine.connect() as conn:
        result = await conn.execute(text("SELECT 'hello'"))
        return {"message": result.scalar_one()}