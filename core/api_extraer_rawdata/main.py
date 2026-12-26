"""
Shim para ejecutar la API localmente sin Docker:

    python main.py

En producción se usa: uvicorn app.main:app (ver Dockerfile).
"""

if __name__ == "__main__":
    import uvicorn

    from app.core.config import HOST, PORT, RELOAD

    uvicorn.run("app.main:app", host=HOST, port=PORT, reload=RELOAD)
