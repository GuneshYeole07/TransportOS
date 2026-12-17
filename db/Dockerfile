# PostgreSQL 16 + PostGIS 3 for both x86 (amd64) and ARM (arm64, e.g. Oracle Ampere).
# The postgis/postgis image is amd64-only, so we add PostGIS to the multi-arch official image.
FROM postgres:16-bookworm
RUN apt-get update \
 && apt-get install -y --no-install-recommends postgresql-16-postgis-3 \
 && rm -rf /var/lib/apt/lists/*
