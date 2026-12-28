FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    SALES_DATA_DIR=/data
WORKDIR /app
COPY requirements.txt requirements-server.txt ./
RUN pip install --no-cache-dir -r requirements-server.txt \
    && useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin sales \
    && install -d -o sales -g sales -m 0700 /data
COPY manage.py check_inventory.py ./
COPY config/ config/
COPY desk/ desk/
USER sales
EXPOSE 8000
CMD ["sh", "-c", "umask 077 && python manage.py migrate --noinput && exec gunicorn config.wsgi:application --bind 0.0.0.0:8000 --workers 1 --threads 4 --timeout 45"]
