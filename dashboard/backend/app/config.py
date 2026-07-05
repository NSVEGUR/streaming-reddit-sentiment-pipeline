from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    use_mock: bool = True
    kafka_broker: str = "localhost:9094"
    kafka_consumer_group: str = "group.dashboard"
    model_registry_path: str = "/models"
    window_seconds: int = 3600
    comment_retention_seconds: int = 180 * 24 * 3600

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}


settings = Settings()

