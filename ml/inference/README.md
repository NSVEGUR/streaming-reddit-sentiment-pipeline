# Sentiment Analysis Inference

The inference works in two modes right now:

- **Mode 1**: keywords are static and read from environment variables (Apple, Android)
- **Mode 2**: keywords are consumed from `sentiment.keyword.requests` Kafka topic

This setting can be controlled by KEYWORD_MODE environment variable (STATIC or DYNAMIC).

In order to test the system with keywords from _sentiment.keyword.requests_, you should run next commands:

1. **Command that prints out messages in `sentiment.results` Kafka topic**

```sh
docker exec -it kafka kafka-console-consumer.sh --bootstrap-server localhost:9092 --topic sentiment.results --from-beginning --property print.key=true
```

2. **Command that allows to publish new keywords**

```sh
docker exec -it kafka kafka-console-producer.sh --bootstrap-server localhost:9092 --topic sentiment.keyword.requests
```

After running this command, one can enter a text like this:

```json
{ "keywords": ["Microsoft", "Google"], "requested_at_utc": 1781900164 }
```

```json
{ "keywords": ["car", "cat"], "requested_at_utc": 1781900164 }
```

3. **Command to run the whole pipeline**

```sh
./scripts/benchmark.sh 5000
```

4. **Command to smoke test the P4 model handoff**

```sh
python -m ml.inference.smoke_model_registry \
  --registry ./models \
  --sample-file docs/sample_clean_1000.jsonl \
  --keywords Android,Apple
```
