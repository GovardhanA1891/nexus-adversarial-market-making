FROM python:3.13.14-slim@sha256:9662417aace5ae7b8e2609cce472b72a8958e134ba372808abe9cc1a0c0125e6

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src

WORKDIR /app

COPY requirements.txt requirements.lock ./

RUN python -m pip install --no-cache-dir \
    -r requirements.lock

COPY pyproject.toml ./
COPY src/ ./src/
COPY tests/ ./tests/

RUN python -m pytest -q

RUN useradd --create-home nexus \
    && mkdir -p /app/results \
    && chown -R nexus:nexus /app

USER nexus

ENTRYPOINT ["python", "-m", "mm.cli"]

CMD ["--demo"]