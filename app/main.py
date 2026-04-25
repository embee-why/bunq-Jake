from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api.routes import router
from app.api.chat_routes import chat_router

app = FastAPI(
    title="Zero-Friction Insurance Claim",
    version="0.1.0",
    description="EU AI Act compliant insurance claim automation using Claude Vision and AWS S3"
)

app.include_router(router, prefix="/api/v1")
app.include_router(chat_router, prefix="/api/v1")

_PUBLIC_DIR = Path(__file__).parent.parent / "public"
app.mount("/static", StaticFiles(directory=_PUBLIC_DIR), name="static")


@app.get("/", include_in_schema=False)
async def index():
    return FileResponse(_PUBLIC_DIR / "index.html")
