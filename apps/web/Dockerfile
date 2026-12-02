FROM node:24-bookworm-slim AS build
WORKDIR /src/apps/web
COPY apps/web/package*.json ./
RUN npm ci
COPY apps/web .
COPY packages /src/packages
ENV NEXT_TELEMETRY_DISABLED=1
RUN npm run build
FROM node:24-bookworm-slim
WORKDIR /app
COPY --from=build --chown=node:node /src/apps/web/.next/standalone .
COPY --from=build --chown=node:node /src/apps/web/.next/static apps/web/.next/static
USER node
ENV NODE_ENV=production HOSTNAME=0.0.0.0 PORT=3000 NEXT_TELEMETRY_DISABLED=1
CMD ["node","apps/web/server.js"]
