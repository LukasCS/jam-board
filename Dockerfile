FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY manage.py .
COPY config config
COPY jams jams
# The key given here is used for this one command only; the running site needs its own (JAM_SECRET_KEY).
RUN JAM_SECRET_KEY=only-for-collectstatic python manage.py collectstatic --noinput
RUN useradd --create-home jam && mkdir /data && chown jam /data
USER jam
ENV JAM_DATABASE=/data/db.sqlite3
EXPOSE 8000
CMD ["sh", "-c", "python manage.py migrate --noinput && exec gunicorn config.wsgi --bind 0.0.0.0:8000 --workers 2"]
