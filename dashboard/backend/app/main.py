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
    # startup
    if settings.use_mock:
        logger.info("USE_MOCK=true - seeding store from mock data (no Kafka needed)")
        from app.mock.data import seed_store
        seed_store()
    else:
        logger.info(
            "USE_MOCK=false - starting Kafka consumer (broker=%s)", settings.kafka_broker
        )
        from app.kafka import producer, consumer
        from app.routers.keywords import FIXED_KEYWORDS
        import app.store as store
        # Set fixed keywords immediately so UI shows them before Kafka replay finishes
        store.set_active_keywords(FIXED_KEYWORDS)
        producer.init(settings.kafka_broker)
        # Also publish to Kafka so ml-inference re-syncs on restart
        from app.kafka.producer import publish_keywords
        publish_keywords(FIXED_KEYWORDS)
        logger.info("Default keywords set and published: %s", FIXED_KEYWORDS)
        consumer.start(settings.kafka_broker, settings.kafka_consumer_group)

    yield

    # shutdown 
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
