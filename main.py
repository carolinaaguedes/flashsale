from fastapi import FastAPI

from routes import health, produtos

from routes import health, produtos, reservas

app = FastAPI(title="FlashSale")

app.include_router(health.router)
app.include_router(produtos.router)
app.include_router(reservas.router)