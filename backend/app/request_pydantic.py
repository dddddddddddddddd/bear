from fastapi import APIRouter
from pydantic import BaseModel

class Item(BaseModel):
    name: str
    description: str | None = None
    price: float
    tax: float | None = None

router = APIRouter()

@router.put("/getitems/{item_id}")
async def get_item(item_id: int, item: Item):
    return {"item_id": item_id, "name": item.name, "price": item.price, "tax": item.tax, "description": item.description}
