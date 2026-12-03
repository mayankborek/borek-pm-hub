# Web image of the main instance: the regular frontend image with the Container Apps nginx config.
# Build context: deploy/azure. BASE_IMAGE is the image built from frontend/Dockerfile.
ARG BASE_IMAGE
FROM ${BASE_IMAGE}
COPY nginx.conf /etc/nginx/conf.d/default.conf
