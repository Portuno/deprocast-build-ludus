"""Punto de entrada para Vercel (y para `uvicorn app:app`)."""
from ludus.api import create_app

app = create_app()
