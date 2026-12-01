FROM python:3.12-slim

WORKDIR /srv

COPY deploy/server/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY deploy/server/ .

ENV DB_PATH=/data/ziwei.db
EXPOSE 8000

CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000"]
