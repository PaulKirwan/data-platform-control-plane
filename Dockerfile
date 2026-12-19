FROM python:3.12.10-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src

WORKDIR /app

RUN groupadd --system controlplane \
    && useradd --system --gid controlplane --create-home controlplane

COPY pyproject.toml README.md ./
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY src ./src
COPY config ./config
COPY contracts ./contracts

USER controlplane
EXPOSE 8100

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python3 -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8100/health', timeout=2).read()"

CMD ["uvicorn", "control_plane.api.app:app", "--host", "0.0.0.0", "--port", "8100"]
