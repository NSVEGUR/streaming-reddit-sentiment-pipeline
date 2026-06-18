FROM flink:1.17-scala_2.12-java11

WORKDIR /app

RUN apt-get update && apt-get install -y python3 python3-pip wget

RUN ln -s /usr/bin/python3 /usr/bin/python

RUN wget -P /opt/flink/lib https://repo1.maven.org/maven2/org/apache/flink/flink-sql-connector-kafka/1.17.0/flink-sql-connector-kafka-1.17.0.jar

COPY ml/inference /app/ml/inference
COPY models/latest /models/latest
RUN pip3 install -r /app/ml/inference/requirements.txt

ENV PYTHONPATH=/app
ENV KAFKA_BROKER=kafka:9092
ENV MODEL_REGISTRY_PATH=/models

CMD ["python3", "-m", "ml.inference.flink_inference"]

