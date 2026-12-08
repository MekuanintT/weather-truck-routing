FROM node:22-alpine AS build
WORKDIR /app
COPY package*.json ./
RUN npm ci
COPY . .
# Vite bakes these into the bundle at build time (both values are public by design).
ARG VITE_API_URL=http://localhost:8000/api
ARG VITE_MAPBOX_TOKEN
ENV VITE_API_URL=$VITE_API_URL VITE_MAPBOX_TOKEN=$VITE_MAPBOX_TOKEN
RUN npm run build

FROM nginx:1.27-alpine
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
