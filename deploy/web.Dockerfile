# syntax=docker/dockerfile:1
# The static Data Intelligence app, served under /data/. Build context: the repository root.
FROM node:23-slim AS build
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
# Empty means "use the page's own origin": the app is served from Brain's origin in production.
ARG VITE_DATA_API_BASE=
ENV VITE_DATA_API_BASE=$VITE_DATA_API_BASE
RUN npm run build

FROM nginxinc/nginx-unprivileged:1.27-alpine AS final
COPY deploy/web/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /web/dist /usr/share/nginx/html/data
EXPOSE 8080
HEALTHCHECK --interval=15s --timeout=3s CMD wget -qO- http://127.0.0.1:8080/healthz || exit 1
