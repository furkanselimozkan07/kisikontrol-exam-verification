# Deployment

## 1. Docker

```bash
docker build -t kisikontrol:1.0.0-rc1 .
docker run -d --name kisikontrol -p 8080:8080 \
  -e KISIKONTROL__SERVER__CONTROL_API_KEY="$(openssl rand -base64 36)" \
  -e KISIKONTROL__SERVER__PUBLIC_STREAM_URL="wss://kisikontrol.example.edu.tr/v1/stream" \
  -e KISIKONTROL__SERVER__STREAM_ALLOWED_ORIGINS='["https://esinav.example.edu.tr"]' \
  -e KISIKONTROL__WORKERS__COUNT=48 \
  kisikontrol:1.0.0-rc1
```

The image downloads and verifies the models at build time, runs as a non-root user and uses
`config/default.toml`. Every setting can be overridden with `KISIKONTROL__SECTION__KEY`.
`docker compose up --build` starts the same image locally.

## 2. Reverse proxy (TLS)

KisiKontrol speaks plain HTTP/WebSocket; TLS ends at nginx:

```nginx
map $http_upgrade $connection_upgrade { default upgrade; '' close; }

server {
    listen 443 ssl http2;
    server_name kisikontrol.example.edu.tr;
    ssl_certificate     /etc/ssl/certs/kisikontrol.pem;
    ssl_certificate_key /etc/ssl/private/kisikontrol.key;

    # ADR-0006: never log request bodies; keep access logs minimal for the WebSocket paths.
    location /v1/ {
        proxy_pass http://127.0.0.1:8080;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection $connection_upgrade;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_read_timeout 3600s;
        client_max_body_size 8m;
        access_log off;
    }
    location / { proxy_pass http://127.0.0.1:8080; }
}
```

Restrict `/v1/control` to the e-Sınav backend's network if possible (firewall or `allow/deny`).

## 3. Operations

| Endpoint | Use |
|---|---|
| `GET /health` | 200 when models are loaded (`ready: true`), 503 while starting |
| `GET /metrics` | Prometheus: active sessions, connections, frames received/analysed/dropped, inference time, violations, worker restarts |

Watch `kisikontrol_frames_dropped{reason="backpressure"}` and the inference-time histogram:
rising values mean the server is at capacity (`08-capacity-plan.md`).

Logs are structured JSON on stdout (`logging.json_output = true`), with `session_id` on every
line and all images, tokens and keys redacted.

## 4. Sizing
See [`08-capacity-plan.md`](08-capacity-plan.md). Rule of thumb on a shared vCPU: 4–6 concurrent
students per core at 2 FPS; ~300 MB RAM per worker process.
