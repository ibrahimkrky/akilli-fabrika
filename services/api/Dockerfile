FROM python:3.12-slim
WORKDIR /app
ENV PYTHONPATH=/app/common:/app PYTHONDONTWRITEBYTECODE=1
# PDF raporlarında Türkçe karakterler için DejaVu yazı tipi
RUN apt-get update && apt-get install -y --no-install-recommends fonts-dejavu-core && rm -rf /var/lib/apt/lists/*
COPY services/api/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt
COPY common /app/common
COPY services/api/api /app/api
COPY db/migrations /app/migrations
RUN useradd --create-home --uid 1000 fabrika
USER fabrika
EXPOSE 8000
# nginx arkasında: istemci adresi X-Forwarded-For başlığından (yalnızca 127.0.0.1:8000 dışarı açık)
CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
