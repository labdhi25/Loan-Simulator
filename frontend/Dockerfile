# Note: VITE_API_URL is a build-time variable for Vite — it is baked into the
# static bundle at build time, so pass it as a build arg, e.g.:
#   docker build --build-arg VITE_API_URL=http://localhost:8000 -t loan-simulator-frontend .
FROM node:24-alpine AS build
WORKDIR /app
ARG VITE_API_URL=http://localhost:8000
ENV VITE_API_URL=$VITE_API_URL
COPY package.json package-lock.json* ./
RUN npm install
COPY . .
RUN npm run build

FROM nginx:alpine
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
