# Livestock Registry — Celery image (worker and beat, chosen by CELERY_APP).
#
# The worker runs the activity outbox, projection reconciliation, partition
# maintenance and the sample events; beat schedules them.
#
# Build context = repo root.
ARG RP_VERSION=1.3.0-rc.898
FROM openg2p/openg2p-registry-celery:${RP_VERSION}

ENV REGISTRY_EXTENSION_MODULE=openg2p_registry_livestock_extension

COPY livestock-extension/ /app/livestock-extension/
RUN pip install --no-cache-dir /app/livestock-extension
