# syntax=docker/dockerfile:1
# Step 1: Build the Vite app
FROM node:20-alpine AS build
WORKDIR /app
COPY package*.json ./
# The npm cache survives between builds, so a changed package-lock downloads only what is new.
RUN --mount=type=cache,target=/root/.npm npm ci --prefer-offline --no-audit --no-fund
COPY . .
ARG VITE_API_URL
ENV VITE_API_URL=$VITE_API_URL
# Error reporting to GlitchTip; empty = off.
ARG VITE_GLITCHTIP_DSN=""
ENV VITE_GLITCHTIP_DSN=$VITE_GLITCHTIP_DSN
ARG VITE_GLITCHTIP_ENVIRONMENT=""
ENV VITE_GLITCHTIP_ENVIRONMENT=$VITE_GLITCHTIP_ENVIRONMENT
# Bundle only. Type checking (tsc -b, part of `npm run build`) runs before every push; on the
# 2-CPU / 4 GB server it doubled the build time and memory.
RUN npx vite build

# Step 2: Serve the files using Nginx
FROM nginx:alpine
COPY --from=build /app/dist /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf
EXPOSE 80
CMD ["nginx", "-g", "daemon off;"]
