FROM node:24-slim AS ui
WORKDIR /ui
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build && node -e "const fs=require('fs'),m=require('./build/asset-manifest.json'),h=fs.readFileSync('build/index.html','utf8'); if(!m.entrypoints.length || !m.entrypoints.every(p=>fs.existsSync('build/'+p)&&h.includes(p)))process.exit(1)"

FROM python:3.14-slim AS server
WORKDIR /app/backend
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
RUN apt-get update && apt-get install -y --no-install-recommends nginx fonts-dejavu-core && rm -rf /var/lib/apt/lists/*
ENV PYTHONDONTWRITEBYTECODE=1 JOURNAL_STATE=/state
RUN pip install --no-cache-dir opencv-python-headless==4.13.0.92 numpy==2.4.2 qrcode==8.2
COPY backend/ ./
COPY proxy/conf/nginx.conf /app/nginx.conf
COPY devops/container.py /app/container.py
COPY --from=ui /ui/build /app/frontend/build
COPY frontend/src/static/journal98.svg /app/frontend/src/static/
CMD ["python", "/app/container.py"]
