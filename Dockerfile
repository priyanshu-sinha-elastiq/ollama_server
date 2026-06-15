FROM python:3.11-slim AS base

ENV PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

RUN pip install --no-cache-dir uv

COPY pyproject.toml ./
RUN uv pip install --system --no-cache .

COPY app ./app

EXPOSE 11435
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "11435"]
