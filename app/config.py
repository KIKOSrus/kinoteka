import os

from dotenv import load_dotenv

load_dotenv()

SECRET_KEY = os.getenv("SECRET_KEY", "GUGUGAGA")
JWT_ALGORITHM = os.getenv("JWT_ALGORITHM", "HS256")
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "60"))

# gRPC Recommender Service (ЛР№3)
RECOMMENDER_ADDR = os.getenv("RECOMMENDER_ADDR", "localhost:50051")
RECOMMENDER_TIMEOUT = float(os.getenv("RECOMMENDER_TIMEOUT", "3"))  # секунды (deadline вызова)

# RabbitMQ (ЛР№4). Пустая строка — события не публикуются.
RABBITMQ_URL = os.getenv("RABBITMQ_URL", "amqp://kinoteka:kinoteka@localhost:5672/%2F")
