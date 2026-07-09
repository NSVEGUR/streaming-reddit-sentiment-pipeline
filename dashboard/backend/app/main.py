import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.routers import sentiment, keywords, pipeline, models

logging.basicConfig(
    level=logging.INFO,
    format="%(levelname)s  %(name)s  %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    if settings.use_mock:
        logger.info("USE_MOCK=true - seeding store from mock data (no Kafka needed)")
        from app.mock.data import seed_store
        seed_store()
    else:
        logger.info(
            "USE_MOCK=false - starting Kafka consumer (broker=%s)", settings.kafka_broker
        )
        from app.kafka import producer, consumer
        from app.routers.keywords import ALL_DEFAULT_KEYWORDS, DEFAULT_KEYWORD_GROUPS
        import app.store as store
        from app import redis_client as _rc

        _rc.connect()

        restored_data = _rc.load_all_data()
        if restored_data:
            store.bulk_load(restored_data)
            logger.info("Restored data for %d keywords from Redis", len(restored_data))

        if _rc.load_groups() is None:
            _rc.save_groups(DEFAULT_KEYWORD_GROUPS)
            logger.info("Seeded default keyword groups in Redis")

        stored_kws = _rc.load_keywords()
        keywords_to_start = stored_kws if stored_kws is not None else ALL_DEFAULT_KEYWORDS
        if stored_kws:
            logger.info("Restored keywords from Redis: %s", stored_kws)

        store.set_active_keywords(keywords_to_start)
        producer.init(settings.kafka_broker)
        from app.kafka.producer import publish_keywords
        publish_keywords(keywords_to_start)
        logger.info("Keywords set and published: %s", keywords_to_start)
        consumer.start(settings.kafka_broker, settings.kafka_consumer_group)

    yield

    if not settings.use_mock:
        from app.kafka import producer
        producer.flush()
        logger.info("Kafka producer flushed on shutdown")


app = FastAPI(
    title="Sentiment Dashboard API",
    description=(
        "Backend API for the Reddit Sentiment Dashboard.\n\n"
        "Set `USE_MOCK=true` (default) for development without Kafka. "
        "Set `USE_MOCK=false` in production (requires confluent-kafka + librdkafka)."
    ),
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

app.include_router(sentiment.router, prefix="/api")
app.include_router(keywords.router,  prefix="/api")
app.include_router(pipeline.router,  prefix="/api")
app.include_router(models.router,    prefix="/api")
