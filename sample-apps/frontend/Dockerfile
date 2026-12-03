
# Build stage: use the Mac's native architecture
FROM node:20-alpine AS build

WORKDIR /app

ARG VITE_KEYCLOAK_URL
ARG VITE_KEYCLOAK_REALM=pingidentity-ciam
ARG VITE_KEYCLOAK_CLIENT_ID=customer-portal
ARG VITE_API_URL=https://customer-portal-api-nakerikantiramu45-dev.apps.rm3.7wse.p1.openshiftapps.com

ENV VITE_KEYCLOAK_URL=$VITE_KEYCLOAK_URL
ENV VITE_KEYCLOAK_REALM=$VITE_KEYCLOAK_REALM
ENV VITE_KEYCLOAK_CLIENT_ID=$VITE_KEYCLOAK_CLIENT_ID
ENV VITE_API_URL=$VITE_API_URL

COPY package*.json ./

RUN npm install

COPY . .

RUN npm run build

# Runtime stage: Docker selects the target architecture
FROM nginxinc/nginx-unprivileged:1.27-alpine

COPY --from=build /app/dist /usr/share/nginx/html

EXPOSE 8080

