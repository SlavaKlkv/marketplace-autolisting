# Локальные 127.0.0.1:{5173,9000} для remotely-managed Cloudflare Tunnel
# (в dashboard ingress указан localhost; в Docker это не frontend/s3).
FROM alpine:3.21
RUN apk add --no-cache socat
COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh
ENTRYPOINT ["/entrypoint.sh"]
