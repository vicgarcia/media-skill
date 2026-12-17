# Debian 12 with only apt packages: ffmpeg 5.1 (the oldest supported), ImageMagick 6
# (must be reported unusable), and whisper.cpp built from source with the tiny.en model.
FROM debian:12
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
      python3 ffmpeg imagemagick libimage-exiftool-perl tesseract-ocr poppler-utils fonts-dejavu-core \
      espeak-ng build-essential cmake git ca-certificates curl \
    && rm -rf /var/lib/apt/lists/*
RUN git clone --depth 1 https://github.com/ggml-org/whisper.cpp /opt/whisper.cpp \
    && cmake -S /opt/whisper.cpp -B /opt/whisper.cpp/build -DBUILD_SHARED_LIBS=OFF -DGGML_NATIVE=OFF \
    && cmake --build /opt/whisper.cpp/build -j --config Release --target whisper-cli \
    && cp /opt/whisper.cpp/build/bin/whisper-cli /usr/local/bin/ \
    && mkdir -p /root/.cache/whisper.cpp \
    && curl -fsSLo /root/.cache/whisper.cpp/ggml-tiny.en.bin https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-tiny.en.bin
WORKDIR /repo
