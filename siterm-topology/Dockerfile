FROM python:3.11-slim AS sources

# The topology service builds the diagrams with SiteRM's own diagram builder and serves them with
# the React Flow viewer the SiteRM Frontend ships, so both come from one pinned SiteRM commit.
ARG SITERM_REF=1ef3afff0b269f13c623a87c3b1a3cf316692501
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates nodejs npm && rm -rf /var/lib/apt/lists/*
RUN git init -q /tmp/siterm && \
    git -C /tmp/siterm fetch -q --depth 1 https://github.com/groundsada/siterm "$SITERM_REF" && \
    git -C /tmp/siterm checkout -q FETCH_HEAD && \
    mkdir -p /opt/lib/SiteRMLibs && touch /opt/lib/SiteRMLibs/__init__.py && \
    cp /tmp/siterm/src/python/SiteRMLibs/TopologyDiagram.py /tmp/siterm/src/python/SiteRMLibs/TopologyLayout.py \
       /tmp/siterm/src/python/SiteRMLibs/DefaultParams.py /opt/lib/SiteRMLibs/ && \
    cd /tmp/siterm/src/topology-ui && npm ci --no-audit --no-fund && npm run build && \
    mkdir -p /opt/viewer/fonts /opt/grafana-panel/fonts && \
    cp /tmp/siterm/src/html/assets/js/topology.bundle.js /tmp/siterm/src/html/assets/js/topology.bundle.css /opt/viewer/ && \
    cp /tmp/siterm/src/html/assets/fonts/*.woff2 /opt/viewer/fonts/ && \
    cp /tmp/siterm/src/html/assets/js/topology.bundle.js /opt/grafana-panel/ && \
    sed 's|/assets/fonts/|fonts/|' /tmp/siterm/src/html/assets/js/topology.bundle.css > /opt/grafana-panel/topology.bundle.css && \
    cp /tmp/siterm/src/html/assets/fonts/*.woff2 /opt/grafana-panel/fonts/

FROM python:3.11-slim

RUN pip3 install --no-cache-dir pyyaml

COPY --from=sources /opt/lib /opt/lib
COPY --from=sources /opt/viewer /opt/viewer
COPY --from=sources /opt/grafana-panel /opt/grafana-panel
COPY topoproxy.py /opt/topoproxy.py
COPY sensomodel.py /opt/sensomodel.py
COPY world-map.svg /opt/world-map.svg
COPY test_topoproxy.py /opt/test_topoproxy.py
COPY model-fixture.ttl /opt/model-fixture.ttl
COPY grafana-panel/plugin.json grafana-panel/module.js grafana-panel/viewer.html /opt/grafana-panel/

# Grafana serves plugin files with a cache key of the plugin version, so every build stamps its
# own version; otherwise browsers keep an older module.
ARG PLUGIN_VERSION=dev
RUN cd /opt/grafana-panel && \
    sed -i "s/\"version\": \"[^\"]*\"/\"version\": \"$PLUGIN_VERSION\"/" plugin.json && \
    sed -i "s/var VERSION = \"[^\"]*\"/var VERSION = \"$PLUGIN_VERSION\"/" module.js && \
    grep -o '"version": "[^"]*"' plugin.json


ENV PYTHONPATH=/opt/lib \
    TOPO_VIEWER_DIR=/opt/viewer \
    WORLD_MAP_SVG=/opt/world-map.svg

# Reads the token files and prometheus.yml (both mode 0644) as an unprivileged user.
USER 65534
EXPOSE 9098

CMD ["python3", "/opt/topoproxy.py"]
