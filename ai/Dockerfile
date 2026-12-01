FROM python:3.12.15-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HF_HOME=/models/hf
WORKDIR /app

RUN pip install --index-url https://download.pytorch.org/whl/cpu torch==2.15.0

COPY ai/requirements.txt ai/requirements.txt
RUN pip install -r ai/requirements.txt

COPY ai/ ai/

RUN useradd --create-home --uid 1000 app && mkdir -p /models/hf && chown -R app /models
USER app

EXPOSE 8001
CMD ["uvicorn", "ai.main:app", "--host", "0.0.0.0", "--port", "8001"]
