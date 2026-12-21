# One offline service: the FastAPI backend, the bundled UI under app/static and the pinned data/ assets.
# The build may fetch the pinned Python wheels; the running container makes no external requests.
FROM python:3.11.9-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    JAUNT_DATA_DIR=/app/data

WORKDIR /app

# Runtime dependencies come from pyproject.toml, held to the versions the test suite ran with.
COPY pyproject.toml constraints.txt ./
RUN python -c "import tomllib; print('\n'.join(tomllib.load(open('pyproject.toml', 'rb'))['project']['dependencies']))" \
        > /tmp/runtime-requirements.txt \
    && pip install -r /tmp/runtime-requirements.txt -c constraints.txt \
    && rm /tmp/runtime-requirements.txt \
    && useradd --system --uid 10001 --no-create-home --shell /usr/sbin/nologin jaunt

COPY app ./app
COPY data ./data

USER jaunt
EXPOSE 8000

# /api/health returns 503 while the graphs load on a background thread and 200 once they are ready.
HEALTHCHECK --interval=5s --timeout=3s --start-period=90s --retries=12 \
    CMD ["python", "-c", "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=2).status == 200 else 1)"]

CMD ["uvicorn", "app.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
