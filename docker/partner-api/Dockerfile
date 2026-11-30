# Livestock Registry — partner-api image.
#
# Thin layer over the registry-platform base image: installs the livestock
# extension and selects it with REGISTRY_EXTENSION_MODULE. ENV defaults and the
# migrate + gunicorn CMD come from the base image. The extension's migration
# creates the Animal and Veterinarian register tables; the platform's creates the
# LivestockEvent activity tables (partitioned, append-only).
#
# Keep RP_VERSION in lockstep with the openg2p-registry dependency in
# helm/openg2p-livestock-registry/Chart.yaml (scripts/bump-rp-version.sh).
#
# Build context = repo root.
ARG RP_VERSION=0.0.0-develop.863
FROM openg2p/openg2p-registry-partner-api:${RP_VERSION}

ENV REGISTRY_EXTENSION_MODULE=openg2p_registry_livestock_extension

COPY livestock-extension/ /app/livestock-extension/
RUN pip install --no-cache-dir /app/livestock-extension
