# Livestock Registry — DB-seed image.
#
# The base image's entrypoint runs every *.sql under /seed/meta_data (sorted).
# The Livestock Registry seed is:
#   activity-metadata/        LivestockEvent activity types (JSON Schemas, rules) and indicators
#   awe-integration/          Animal / Veterinarian change requests and intake forms -> AWE policy keys
#   data-models/, registry-outbound-messages-templates/
#                             DCI output: the Animal record and the events
#   register-metadata/        the registers (Animal, Veterinarian, LivestockEvent), their
#                             screens, search and intake forms, and the DCI template documents
#   registry-configurations/  the staff portal's name, theme and languages
#   reporting-views/          lsr_rpt_* views
#   awe_meta_data/            approval policies + this release's callback secret
#                             (run against the shared AWE database)
# templates/ (DCI output templates) are uploaded to the object store.
# No code lists: the registry reads them live from Master Data (the country
# pack's agriculture domain, LIVESTOCK_* lists, loaded by the master-data chart).
#
# Sample data (LOAD_SAMPLE_DATA=true), inserted by load_sample_data.py as
# approved records: the country pack's samples/veterinarians.json in
# openg2p-data, and the animals of its samples/animals.json. The base image
# carries openg2p-data from when it was built; it is fetched again here so the
# sample vets and animals are those of this build. Sample events are created through the
# APIs by the platform's sample task.
#
# Build context = repo root.
ARG RP_VERSION=0.0.0-develop.861
FROM openg2p/openg2p-registry-db-seed:${RP_VERSION}

ARG OPENG2P_DATA_REPO=https://github.com/openg2p/openg2p-data.git
ARG OPENG2P_DATA_BRANCH=develop
RUN rm -rf /openg2p-data && mkdir -p /openg2p-data && cd /openg2p-data \
    && git init -q \
    && git remote add origin ${OPENG2P_DATA_REPO} \
    && git fetch -q --depth 1 origin ${OPENG2P_DATA_BRANCH} \
    && git checkout -q FETCH_HEAD \
    && rm -rf /openg2p-data/.git

RUN rm -rf /seed/meta_data/* /seed/awe_meta_data/* /seed/templates/* /seed/seed-data/*

COPY livestock-extension/src/openg2p_registry_livestock_extension/meta_data/     /seed/meta_data/
COPY livestock-extension/src/openg2p_registry_livestock_extension/awe_meta_data/ /seed/awe_meta_data/
COPY livestock-extension/src/openg2p_registry_livestock_extension/templates/     /seed/templates/

# The registry's own sample loader: the entrypoint keeps the hook, the variant
# supplies the loader (as the Farmer, Crop Sown and Agents Registries do).
COPY docker/db-seed/load_sample_data.py /seed/load_sample_data.py
RUN chmod +x /seed/load_sample_data.py
