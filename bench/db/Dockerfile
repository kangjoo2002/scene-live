FROM postgres:17-bookworm@sha256:b05ed042e6779f57c6a9b67eb475035c254a7ac8b6dfb1280491aa5bd83da3b8
ARG GIS=3.6.4+dfsg-2.pgdg12+1
RUN apt-get update -qq && apt-get install -y --no-install-recommends ca-certificates && echo 'deb [signed-by=/usr/local/share/keyrings/postgres.gpg.asc] https://apt-archive.postgresql.org/pub/repos/apt bookworm-pgdg-archive main' > /etc/apt/sources.list.d/archive.list \
 && apt-get update -qq \
 && apt-get install -y --no-install-recommends postgresql-17-postgis-3=$GIS postgresql-17-postgis-3-scripts=$GIS \
 && rm -rf /var/lib/apt/lists/*
