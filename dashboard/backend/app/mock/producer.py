"""
Mock Kafka producer — publishes Schema C messages to sentiment.results.

Pumps all 4320 mock data points (720 windows × 6 keywords) to the real Kafka
topic so you can test the backend Kafka consumer without needing Flink running.

Usage (from dashboard/backend/):
    python -m app.mock.producer                          # all keywords, 50 msg/s
    python -m app.mock.producer --speed 5                # slow-motion, easy to watch
    python -m app.mock.producer --keywords Android Apple # subset of keywords
    python -m app.mock.producer --broker localhost:9094 --speed 100
"""
import argparse
import json
import time
import sys

from app.mock.data import KEYWORDS, WINDOW_HOURS, _generate_window


def main() -> None:
    parser = argparse.ArgumentParser(description="Publish mock Schema C data to Kafka")
    parser.add_argument("--broker",   default="localhost:9094")
    parser.add_argument("--speed",    type=float, default=50, help="Messages per second")
    parser.add_argument("--keywords", nargs="+",  default=list(KEYWORDS.keys()))
    args = parser.parse_args()

    try:
        from confluent_kafka import Producer
    except ImportError:
        print("ERROR: confluent-kafka not installed — run: pip install confluent-kafka")
        sys.exit(1)

    producer = Producer({"bootstrap.servers": args.broker})
    delay = 1.0 / args.speed
    total = len(args.keywords) * WINDOW_HOURS
    sent = 0

    print(f"Publishing {total} messages → sentiment.results")
    print(f"Broker: {args.broker} | Speed: {args.speed} msg/s | Keywords: {args.keywords}")
    print("Ctrl+C to stop early\n")

    try:
        for i in range(WINDOW_HOURS):
            for keyword in args.keywords:
                point = _generate_window(keyword, i)
                msg = {"keyword": keyword, **point}
                key = f"{keyword}|{point['window_start_utc']}"
                producer.produce(
                    "sentiment.results",
                    key=key.encode(),
                    value=json.dumps(msg).encode("utf-8"),
                )
                producer.poll(0)
                sent += 1
                if sent % 200 == 0:
                    print(f"  {sent}/{total} sent...")
                time.sleep(delay)
    except KeyboardInterrupt:
        print(f"\nStopped early — {sent} messages sent.")

    producer.flush(timeout=5)
    print(f"\nDone — {sent}/{total} messages published to sentiment.results.")


if __name__ == "__main__":
    main()
