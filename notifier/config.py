import os

from dotenv import load_dotenv

load_dotenv()

RABBITMQ_URL = os.getenv("RABBITMQ_URL", "amqp://kinoteka:kinoteka@localhost:5672/%2F")
QUEUE_NAME = os.getenv("NOTIFIER_QUEUE", "notifications")

# Должны совпадать с API Service: токены выпускает он, проверяем мы
SECRET_KEY = os.getenv("SECRET_KEY", "GUGUGAGA")
JWT_ALGORITHM = os.getenv("JWT_ALGORITHM", "HS256")
