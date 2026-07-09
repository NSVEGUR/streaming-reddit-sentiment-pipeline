FROM flink:1.17-scala_2.12-java11

WORKDIR /app

RUN apt-get update && apt-get install -y \
        python3 python3-dev python3-pip wget build-essential openjdk-11-jdk-headless \
        librdkafka-dev \
        --no-install-recommends \
    && JDK_INC=$(find /usr/lib/jvm -name "jni.h" 2>/dev/null | head -1 | xargs dirname) \
    && mkdir -p "$JAVA_HOME/include" \
    && [ -n "$JDK_INC" ] && cp -r "$JDK_INC/." "$JAVA_HOME/include/" \
    && rm -rf /var/lib/apt/lists/*

RUN ln -s /usr/bin/python3 /usr/bin/python

RUN wget -P /opt/flink/lib https://repo1.maven.org/maven2/org/apache/flink/flink-sql-connector-kafka/1.17.0/flink-sql-connector-kafka-1.17.0.jar

COPY ml/inference /app/ml/inference
RUN pip3 install -r /app/ml/inference/requirements.txt

ENV PYTHONPATH=/app
ENV KAFKA_BROKER=kafka:9092
ENV MODEL_REGISTRY_PATH=/models

ENV PYTHONUNBUFFERED=1

CMD ["python3", "-m", "ml.inference.flink_inference"]
