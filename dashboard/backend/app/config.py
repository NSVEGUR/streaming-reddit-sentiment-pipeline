from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    use_mock: bool = True
    kafka_broker: str = "localhost:9094"
    kafka_consumer_group: str = "group.dashboard"
    model_registry_path: str = "/models"
    window_seconds: int = 3600

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}

    # PRODUCTION:
    #   USE_MOCK=false
    #   KAFKA_BROKER=kafka:9092          (inside Docker network)
    #   MODEL_REGISTRY_PATH=/models      (mounted shared volume)


settings = Settings()
