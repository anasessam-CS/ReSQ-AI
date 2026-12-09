FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 \
    RESQ_REQUIRE_DEMO_AUTH=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && useradd --create-home --uid 1000 resq \
    && install -d -o resq -g resq -m 700 /app/.resq-local
COPY --chown=resq:resq web_api.py resq_engine.py operation_store.py gemini_key_store.py google_maps.py ./
COPY --chown=resq:resq web/ ./web/
USER resq
EXPOSE 7860
CMD ["uvicorn", "web_api:app", "--host", "0.0.0.0", "--port", "7860"]
