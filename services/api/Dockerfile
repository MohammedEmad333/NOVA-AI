FROM python:3.12-slim
WORKDIR /api
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --uid 10001 --create-home nova
COPY alembic.ini .
COPY migrations migrations
COPY nova nova
USER nova
ENV PYTHONDONTWRITEBYTECODE=1
CMD ["uvicorn","nova.main:app","--host","0.0.0.0","--port","8000","--no-access-log"]
