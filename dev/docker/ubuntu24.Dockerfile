# Ubuntu 24.04 set up the way the README says: apt tools plus ImageMagick 7's
# portable Linux build from its GitHub release (apt's imagemagick is version 6).
FROM ubuntu:24.04
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
      python3 ffmpeg libimage-exiftool-perl tesseract-ocr poppler-utils fonts-dejavu-core espeak-ng \
      ca-certificates curl xz-utils \
    && rm -rf /var/lib/apt/lists/*
RUN arch=$(uname -m | sed 's/x86_64/x64/; s/aarch64/arm64/') \
    && url=$(curl -fsSL https://api.github.com/repos/ImageMagick/ImageMagick/releases/latest \
             | grep -o "https://[^\"]*portable-Q16-HDRI-linux-$arch.tar.xz") \
    && curl -fsSL "$url" | tar -xJ -C /opt \
    && ln -sf "$(ls -d /opt/ImageMagick-*-portable-Q16-HDRI-linux-$arch | tail -1)/bin/magick" /usr/local/bin/magick
WORKDIR /repo
