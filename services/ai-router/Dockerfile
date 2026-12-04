FROM python:3.12-slim
WORKDIR /gateway
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --uid 10001 --create-home nova
COPY config.yaml .
USER nova
ENV LITELLM_LOCAL_MODEL_COST_MAP=True
CMD ["litellm","--config","/gateway/config.yaml","--host","0.0.0.0","--port","4000"]
