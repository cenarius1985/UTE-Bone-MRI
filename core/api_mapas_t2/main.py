"""Wrapper de uvicorn para arranque local (fuera del contenedor)."""
import uvicorn
from app.core.config import HOST, PORT, RELOAD


if __name__ == "__main__":
    uvicorn.run("app.main:app", host=HOST, port=PORT, reload=RELOAD)
