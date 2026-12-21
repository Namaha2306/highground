# Frontend + API gateway image (nginx).
# APP_VERSION switches on the features of each release, so the same code builds
# v1 and v2 for the rolling-update demo:
#   docker build --build-arg APP_VERSION=v1 -t highground-frontend:v1 services/frontend
#   docker build --build-arg APP_VERSION=v2 -t highground-frontend:v2 services/frontend
FROM nginx:1.27-alpine

ARG APP_VERSION=v1
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY html/ /usr/share/nginx/html/

# config.js tells the UI which version it is and which features are switched on.
RUN if [ "$APP_VERSION" = "v2" ]; then CONTACTS=true; else CONTACTS=false; fi && \
    printf 'window.HIGHGROUND = { version: "%s", features: { emergencyContacts: %s } };\n' \
      "$APP_VERSION" "$CONTACTS" > /usr/share/nginx/html/config.js

EXPOSE 80
