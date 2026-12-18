FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

# System dependencies (MySQL client + build tools)
RUN apt-get update && apt-get install -y --no-install-recommends \
    default-libmysqlclient-dev \
    build-essential \
    pkg-config \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Build-time dummy env vars (sirf collectstatic ke liye; runtime env real values dega)
ENV SECRET_KEY=build-only-secret \
    DEBUG=False \
    ALLOWED_HOSTS=localhost,127.0.0.1 \
    DATABASE_URL=sqlite:///build-dummy.db

RUN python manage.py collectstatic --noinput

EXPOSE 8000

# AI/ML models (YOLOv8/Whisper) memory lete hain → workers kam, threads zyada
CMD ["gunicorn", "dashboard_project.wsgi:application", \
     "--bind", "0.0.0.0:8000", \
     "--workers", "2", \
     "--threads", "4", \
     "--timeout", "300", \
     "--access-logfile", "-", \
     "--error-logfile", "-"]