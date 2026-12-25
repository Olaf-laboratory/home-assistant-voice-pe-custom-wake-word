#!/command/with-contenv bash
set -e
mkdir -p /share/wake_word_trainer /data/tls
if [ ! -f /data/tls/cert.pem ]; then
  openssl req -x509 -newkey rsa:2048 -nodes -days 3650 -subj "/CN=wake-word-trainer" \
    -keyout /data/tls/key.pem -out /data/tls/cert.pem >/dev/null 2>&1
fi
cd /app
exec python3 -u /app/server.py
