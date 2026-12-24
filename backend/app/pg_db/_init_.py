from fastapi import FastAPI
from contextlib import asynccontextmanager
from backend.app.pg_db.db_connnect import init_db

@asynccontextmanager
async def life_span(app: FastAPI):
    # 在应用启动时执行的代码
    print(f"server is starting...")
    await init_db()
    yield 
    # 在应用关闭时执行的代码
    print(f"server is stopping...")
    version = "0.1.0"
    app = FastAPI(
        title = "sign up assistant",
        description = "sign up assistant",
        version = version,      
        lifespan=life_span)