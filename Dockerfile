FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

ENV PUBLIC_MODE=1
ENV AUTO_SCAN=0
ENV SCAN_INTERVAL_MINUTES=0
ENV DEFAULT_SCAN_SIZE=500
ENV HOST=0.0.0.0
ENV PORT=8765

EXPOSE 8765

CMD ["python", "app.py", "--no-browser"]
