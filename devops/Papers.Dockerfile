FROM school-journal:dev
RUN pip install --no-cache-dir opencv-python-headless==4.13.0.92 numpy==2.4.2 qrcode==8.2
RUN sed -i 's|http://deb.debian.org|https://deb.debian.org|g' /etc/apt/sources.list.d/debian.sources && apt-get -o Acquire::Retries=1 update -qq && apt-get install -y --no-install-recommends tesseract-ocr-eng tesseract-ocr-rus tesseract-ocr && rm -rf /var/lib/apt/lists/*
