# ScaleEzy Logistics (FastAPI, Python). The admin page is already built, in src/admin_page/site.
# One process only: rate limits are kept in memory, and every process would run the background work (bookings, money).
# Settings are never in the image: they are given when it starts. On a live server ENVIRONMENT=production is a must.
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && pip freeze > /versions.txt
COPY src ./src
COPY resources ./resources
# The pincode file is opened for writing (new pincodes are remembered), and SQLite needs its whole folder writable.
RUN chown -R 1000:1000 resources/csv
USER 1000:1000
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
EXPOSE 8001
# access_guard.py reads the visitor's address from X-Forwarded-For itself; uvicorn must not change it.
CMD ["python", "-m", "uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "8001", "--no-proxy-headers"]
