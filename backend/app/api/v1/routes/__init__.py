from fastapi import APIRouter

from app.api.v1.routes import prompt

router = APIRouter()
router.include_router(prompt.router, tags=["prompt"])
