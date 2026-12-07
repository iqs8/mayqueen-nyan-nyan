FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Dependencies first, so code changes don't reinstall them.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY src/ .

# Run as an unprivileged user, not root.
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin app
USER 10001

CMD ["python", "main.py"]
