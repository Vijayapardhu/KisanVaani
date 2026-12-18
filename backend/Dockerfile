FROM python:3.11-slim
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app app
CMD ["sh","-c","python -m app.seed && exec uvicorn app.main:app --no-access-log --host 0.0.0.0 --port 8000"]
