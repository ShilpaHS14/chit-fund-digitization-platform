from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from .database import Base, engine
from .routes import router

Base.metadata.create_all(engine)

app = FastAPI(title="ChitTrust API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://localhost:5174"
    ],
    allow_methods=["*"],
    allow_headers=["*"]
)

app.include_router(router)