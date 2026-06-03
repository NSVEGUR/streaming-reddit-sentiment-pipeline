FROM flink:1.17-scala_2.12-java11

WORKDIR /app

RUN apt-get update && apt-get install -y python3 python3-pip wget

RUN ln -s /usr/bin/python3 /usr/bin/python

RUN wget -P /opt/flink/lib https://repo1.maven.org/maven2/org/apache/flink/flink-sql-connector-kafka/1.17.0/flink-sql-connector-kafka-1.17.0.jar

COPY requirements.txt .
RUN pip3 install -r requirements.txt

COPY . .

CMD ["python3", "flink_job.py"]
