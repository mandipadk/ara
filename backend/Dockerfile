FROM python:3.11-slim

# Prevent Python from buffering stdout/stderr (important for Render logs).
ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

# Install OS-level dependencies required by some Python packages.
RUN apt-get update && \
    apt-get install -y --no-install-recommends gcc && \
    rm -rf /var/lib/apt/lists/*

# Install Python dependencies first (layer caching).
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code.
COPY . .

# Render exposes port 10000 by default for free-tier web services.
EXPOSE 10000

# Single-worker uvicorn — appropriate for the 0.1 CPU / 512 MB Render free tier.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "10000"]
