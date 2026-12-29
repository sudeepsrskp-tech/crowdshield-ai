# Stage 1: Build TypeScript + React + Tailwind production bundle
FROM node:20-alpine AS builder

WORKDIR /app

ARG VITE_API_BASE=http://localhost:5000
ARG VITE_V2_API_BASE=http://localhost:8000
ENV VITE_API_BASE=$VITE_API_BASE \
    VITE_V2_API_BASE=$VITE_V2_API_BASE

COPY package.json package-lock.json ./
RUN npm ci

COPY . .
RUN npm run typecheck && npm run build

# Stage 2: Serve static SPA bundle securely via Nginx
FROM nginx:1.27-alpine AS runtime

COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=builder /app/dist /usr/share/nginx/html

EXPOSE 80
CMD ["nginx", "-g", "daemon off;"]
