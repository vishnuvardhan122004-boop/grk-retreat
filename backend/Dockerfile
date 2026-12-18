FROM python:3.13-slim
ENV PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN DJANGO_SECRET_KEY=build python manage.py collectstatic --noinput
CMD ["sh", "-c", "python manage.py migrate --noinput && python manage.py seed_grk && (python manage.py createsuperuser --noinput || true) && gunicorn config.wsgi --bind 0.0.0.0:${PORT:-8000} --workers 3"]
