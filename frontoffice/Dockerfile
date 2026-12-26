FROM node:22-alpine AS deps
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci

FROM node:22-alpine AS build
WORKDIR /app
ARG NEXT_PUBLIC_BASE_PATH=/frontoffice
ENV NEXT_PUBLIC_BASE_PATH=$NEXT_PUBLIC_BASE_PATH \
    NEXT_OUTPUT=standalone \
    NEXT_TELEMETRY_DISABLED=1
COPY --from=deps /app/node_modules ./node_modules
COPY . .
RUN npm run build

FROM node:22-alpine AS run
WORKDIR /app
ARG NEXT_PUBLIC_BASE_PATH=/frontoffice
ENV BASE_PATH=$NEXT_PUBLIC_BASE_PATH \
    NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1 \
    PORT=3001 \
    HOSTNAME=0.0.0.0
RUN addgroup -S cfms && adduser -S cfms -G cfms
COPY --from=build --chown=cfms:cfms /app/.next/standalone ./
COPY --from=build --chown=cfms:cfms /app/.next/static ./.next/static
COPY --from=build --chown=cfms:cfms /app/public ./public
USER cfms
EXPOSE 3001
HEALTHCHECK --interval=10s --timeout=5s --start-period=15s --retries=15 \
  CMD wget -qO- "http://127.0.0.1:3001${BASE_PATH:-/}" >/dev/null || exit 1
CMD ["node", "server.js"]
