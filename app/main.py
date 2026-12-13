from fastapi import FastAPI

from app.routers import admin, mini

app = FastAPI(title="podcast-subscription-api", version="1.0.0")
app.include_router(mini.router)
app.include_router(admin.router)


@app.get("/healthz", tags=["ops"])
def healthz():
    return {"status": "ok"}
