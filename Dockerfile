FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080

WORKDIR /app

# System dependencies for InsightFace build, OpenCV, and model download
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    curl \
    unzip \
    libgl1 \
    libglib2.0-0 \
    libxcb1 \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies first for better Docker layer caching
COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r requirements.txt

# Pre-download InsightFace antelopev2 model pack and unpack directly into /root/.insightface/models/antelopev2/
RUN mkdir -p /root/.insightface/models/antelopev2 /tmp/antelopev2_unpack \
    && curl -fSL --retry 3 "https://github.com/deepinsight/insightface/releases/download/model-zoo/antelopev2.zip" -o /tmp/antelopev2.zip \
    && unzip -q /tmp/antelopev2.zip -d /tmp/antelopev2_unpack \
    && find /tmp/antelopev2_unpack -type f -name "*.onnx" -exec mv -t /root/.insightface/models/antelopev2/ {} + \
    && rm -rf /tmp/antelopev2.zip /tmp/antelopev2_unpack \
    && ls -la /root/.insightface/models/antelopev2/ \
    && test -f /root/.insightface/models/antelopev2/glintr100.onnx \
    && test -f /root/.insightface/models/antelopev2/scrfd_10g_bnkps.onnx

COPY . .

EXPOSE 8080

CMD ["sh", "-c", "gunicorn --bind 0.0.0.0:${PORT:-8080} --timeout 120 --workers 1 --threads 4 app:app"]
