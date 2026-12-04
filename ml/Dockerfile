# ==================================================================================================
# FOURTH SERVICE - Machine Learning
# Dockerfile: image of the ML service (Flask over HTTPS)
# ==================================================================================================
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app/ ./app/
# Listens on ML_PORT (.env), only inside the Docker network
CMD ["python", "-m", "app.main"]
