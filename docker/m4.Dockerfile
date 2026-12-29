FROM python:3.12-bookworm

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl git gnupg \
    && curl -fsSL https://deb.nodesource.com/setup_22.x | bash - \
    && apt-get install -y --no-install-recommends nodejs \
    && rm -rf /var/lib/apt/lists/*

RUN npm install -g \
    @modelcontextprotocol/server-filesystem@2.6.0 \
    @modelcontextprotocol/server-memory@2.2.4 \
    @bytebase/dbhub@2.9.0 \
    mcp-memory-keeper@0.14.1

RUN python3 -m pip install --no-cache-dir \
    mcp-server-git==2026.12.25 \
    basic-memory==1.1.0

ENV FASTEMBED_CACHE_PATH=/opt/fastembed_cache
RUN mkdir -p /opt/fastembed_cache \
    && python3 -c "from fastembed import TextEmbedding; TextEmbedding('BAAI/bge-small-en-v1.5')" \
    && chmod -R a+rX /opt/fastembed_cache
