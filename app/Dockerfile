# Small official Python image
FROM python:3.12-slim

# No .pyc files, logs go straight to `docker logs`
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Install dependencies first so Docker can cache this layer
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy the application code
COPY . .

# Do not run as root inside the container
RUN useradd --create-home appuser
USER appuser

EXPOSE 5000

# Claude web search can take up to a minute, hence the long timeout
CMD ["gunicorn", "--bind", "0.0.0.0:5000", "--workers", "2", "--timeout", "180", "app:create_app()"]
