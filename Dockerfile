FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /srv

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .

RUN python gen_proto.py \
 && useradd --create-home --uid 10001 app \
 && chown -R app:app /srv
USER app

EXPOSE 8000 8001 50051
CMD ["gunicorn", "-c", "gunicorn.conf.py", "app.main:app"]
  