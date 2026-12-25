ARG BUILD_FROM
FROM $BUILD_FROM
RUN apt-get update \
 && apt-get install -y --no-install-recommends python3 python3-venv python3-dev build-essential git ffmpeg unzip wget openssl ca-certificates libsndfile1 \
 && rm -rf /var/lib/apt/lists/*
RUN python3 -m venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH PIP_NO_CACHE_DIR=1
# audio-metadata fork (unpinned attrs) – same as the official microWakeWord notebook
RUN pip install --upgrade pip wheel setuptools \
 && pip install 'git+https://github.com/whatsnowplaying/audio-metadata@d4ebb238e6a401bb1a5aaaac60c9e2b3cb30929f' \
 && git clone --depth 1 https://github.com/kahrendt/microWakeWord /opt/microWakeWord \
 && pip install -e /opt/microWakeWord \
 && pip install piper-tts==1.9.2 'datasets<4' tensorboard soundfile librosa scipy pyyaml
COPY run.sh /
COPY app /app
RUN chmod +x /run.sh
CMD ["/run.sh"]
