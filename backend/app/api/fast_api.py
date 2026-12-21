from fastapi import APIRouter

router = APIRouter()

@router.get("/hello")
async def hello():
    return {"message": "Hello, World!"}

@router.get("/fast_api")
async def fast_api():
    return {"Welcome to the FastAPIIIIII!"}

