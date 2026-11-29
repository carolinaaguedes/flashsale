from fastapi import APIRouter, HTTPException
from pymongo.errors import PyMongoError
from redis.exceptions import RedisError

from database import mongo_client, redis_client

router = APIRouter(tags=["Saúde da aplicação"])

@router.get("/health")
def verificar_api():
    return {"status": "ok", "servico": "flashsale-teste"}

@router.get("/health/mongo")
def verificar_mongo():
    try:
        mongo_client.admin.command("ping")
    except PyMongoError as erro:
        raise HTTPException(
            status_code=503, detail="MongoDB indisponível"
        ) from erro

    return {"status": "ok", "banco": "mongodb"}


@router.get("/health/redis")
def verificar_redis():
    try:
        redis_client.ping()
    except RedisError as erro:
        raise HTTPException(
            status_code=503, detail="Redis indisponível"
        ) from erro

    return {"status": "ok", "banco": "redis"}