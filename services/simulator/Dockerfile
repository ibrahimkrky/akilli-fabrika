FROM python:3.12-slim
WORKDIR /app
ENV PYTHONPATH=/app/common:/app PYTHONDONTWRITEBYTECODE=1
COPY services/simulator/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt
COPY common /app/common
COPY services/simulator/simulator /app/simulator
RUN useradd --create-home --uid 1000 fabrika
USER fabrika
CMD ["python", "-m", "simulator.main"]
