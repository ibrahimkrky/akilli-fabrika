FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN pip install --no-cache-dir paho-mqtt==2.1.0 "psycopg[binary]==3.2.3" websockets==14.1
COPY loadtest/generator.py /app/generator.py
ENTRYPOINT ["python", "/app/generator.py"]
