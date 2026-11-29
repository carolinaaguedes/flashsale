import os

from pymongo import MongoClient
from redis import Redis

mongo_client = MongoClient(
    os.getenv(
        "MONGO_URI",
        "mongodb://127.0.0.1:27017/?replicaSet=rs0&directConnection=true",
    ),
    serverSelectionTimeoutMS=3000,
)

redis_client = Redis.from_url(
    os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0"),
    socket_connect_timeout=3,
    socket_timeout=3,
)