FROM python:3.12-slim

WORKDIR /app

# Create non-root runtime user
RUN groupadd --system rvks && useradd --system --gid rvks --home /app rvks

# Copy requirements and install (no root build bloat)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy source files
COPY backend/ ./backend/
COPY frontend/ ./frontend/

# Create database volume directory owned by non-root user
RUN mkdir -p /app/backend/database && chown -R rvks:rvks /app

ENV PORT=5000
ENV RVKS_ENV=production
ENV RVKS_BIND_HOST=0.0.0.0
ENV PYTHONUNBUFFERED=1

USER rvks

EXPOSE 5000

CMD ["gunicorn", "--bind", "0.0.0.0:5000", "--workers", "2", "--threads", "4", "--timeout", "60", "backend.app:create_app()"]
