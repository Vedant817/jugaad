FROM python:3.12-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    JUGAAD_FIXTURES=/app/fixtures \
    JUGAAD_DB=/tmp/jugaad.db \
    PORT=8000

COPY requirements.txt pyproject.toml README.md LICENSE ./
COPY src ./src
COPY fixtures ./fixtures

ARG INSTALL_POSTGRES=0
RUN pip install --no-cache-dir -r requirements.txt \
    && if [ "$INSTALL_POSTGRES" = "1" ]; then pip install --no-cache-dir --no-deps . && pip install --no-cache-dir "psycopg[binary]>=3.2"; else pip install --no-cache-dir --no-deps .; fi

EXPOSE 8000

CMD ["sh", "-c", "python -m jugaad.cli serve --host 0.0.0.0 --port ${PORT:-8000} --db ${JUGAAD_DB:-/tmp/jugaad.db}"]
