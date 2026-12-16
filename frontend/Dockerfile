# syntax=docker/dockerfile:1
# Multi-stage сборка frontend: deps -> dev | test | build -> prod
# Использование: docker build --target <dev|test|prod> ./frontend

FROM node:24-alpine AS deps

WORKDIR /app

COPY package.json package-lock.json ./
RUN npm ci

# ── DEV: Vite HMR ────────────────────────────────────────────────────────────
FROM deps AS dev

COPY --chown=node:node index.html vite.config.ts tsconfig.json eslint.config.js .prettierrc playwright.config.ts ./
COPY --chown=node:node e2e ./e2e
COPY --chown=node:node public ./public
COPY --chown=node:node src ./src

RUN chown -R node:node /app

USER node

EXPOSE 5173

CMD ["npm", "run", "dev", "--", "--host", "0.0.0.0", "--port", "5173"]

# ── TEST: ESLint, Prettier, tsc, Vitest и сборка ─────────────────────────────
FROM deps AS test

COPY --chown=node:node index.html vite.config.ts tsconfig.json eslint.config.js .prettierrc playwright.config.ts ./
COPY --chown=node:node e2e ./e2e
COPY --chown=node:node public ./public
COPY --chown=node:node src ./src
COPY --chown=node:node docker-checks.sh /app/docker-checks.sh

RUN chmod 755 /app/docker-checks.sh \
    && chown -R node:node /app

USER node

CMD ["/app/docker-checks.sh"]

# ── Сборка статики для production ────────────────────────────────────────────
FROM deps AS build

COPY . .
RUN npm run build

# ── PROD: unprivileged Nginx без Node.js и исходников ────────────────────────
FROM nginxinc/nginx-unprivileged:alpine AS prod

COPY --from=build /app/dist /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf

EXPOSE 8080

HEALTHCHECK --interval=10s --timeout=5s --start-period=5s --retries=3 \
    CMD ["wget", "-qO-", "http://127.0.0.1:8080/nginx-health"]
