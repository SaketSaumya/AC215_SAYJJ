# ATLAS frontend: build the React app, then serve it with nginx. nginx also proxies /api, /readyz and /healthz to
# the coordinator, so the browser only ever talks to this container (no CORS).
#   docker build -t atlas-frontend src/frontend
#   docker run --rm -p 3000:3000 -e ATLAS_API_URL=http://host.docker.internal:9000 atlas-frontend

FROM node:22-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN npm run build

FROM nginx:1.27-alpine
# The official image renders /etc/nginx/templates/*.template with envsubst at start-up (only defined variables);
# NGINX_ENTRYPOINT_LOCAL_RESOLVERS makes it export NGINX_LOCAL_RESOLVERS from /etc/resolv.conf first.
ENV ATLAS_API_URL=http://coordinator:9000 \
    NGINX_ENTRYPOINT_LOCAL_RESOLVERS=1
COPY nginx/default.conf.template /etc/nginx/templates/default.conf.template
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 3000
