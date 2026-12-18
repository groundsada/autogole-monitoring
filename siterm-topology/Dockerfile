FROM python:3.11-slim AS sources

# The topology service builds the diagrams with SiteRM's own diagram builder and serves them with
# the React Flow viewer the SiteRM Frontend ships, so both come from one pinned SiteRM commit.
ARG SITERM_REF=45b4f31d0b81866ba0475923af67d24867df2f52
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates && rm -rf /var/lib/apt/lists/*
RUN git init -q /tmp/siterm && \
    git -C /tmp/siterm fetch -q --depth 1 https://github.com/groundsada/siterm "$SITERM_REF" && \
    git -C /tmp/siterm checkout -q FETCH_HEAD && \
    mkdir -p /opt/lib/SiteRMLibs && touch /opt/lib/SiteRMLibs/__init__.py && \
    cp /tmp/siterm/src/python/SiteRMLibs/TopologyDiagram.py /tmp/siterm/src/python/SiteRMLibs/TopologyLayout.py \
       /tmp/siterm/src/python/SiteRMLibs/DefaultParams.py /opt/lib/SiteRMLibs/ && \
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
COPY world-map.svg /opt/world-map.svg
COPY test_topoproxy.py /opt/test_topoproxy.py
COPY grafana-panel/plugin.json grafana-panel/module.js grafana-panel/viewer.html /opt/grafana-panel/

# Grafana loads an unsigned plugin only when every file is listed in MANIFEST.txt with its checksum.
RUN cd /opt/grafana-panel && \
    { for file in $(find . -type f ! -name MANIFEST.txt | sed 's|^\./||' | sort); do echo "$file $(sha256sum "$file" | cut -d" " -f1)"; done; } > MANIFEST.txt && \
    cat MANIFEST.txt

ENV PYTHONPATH=/opt/lib \
    TOPO_VIEWER_DIR=/opt/viewer \
    WORLD_MAP_SVG=/opt/world-map.svg

# Reads the token files and prometheus.yml (both mode 0644) as an unprivileged user.
USER 65534
EXPOSE 9098

CMD ["python3", "/opt/topoproxy.py"]
