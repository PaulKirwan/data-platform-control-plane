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
COPY docs/domains/delivery/control-plane/operations/runbooks ./docs/domains/delivery/control-plane/operations/runbooks

USER controlplane
EXPOSE 8100

CMD ["uvicorn", "control_plane.interfaces.api.app:app", "--host", "0.0.0.0", "--port", "8100"]
