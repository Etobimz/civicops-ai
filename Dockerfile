FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py site_probe.py db_tools.py service_guide.py .
COPY static static
EXPOSE 8000
CMD ["sh","-c","exec uvicorn app:app --host 0.0.0.0 --port \"${PORT:-8000}\" --no-access-log --workers 1"]
