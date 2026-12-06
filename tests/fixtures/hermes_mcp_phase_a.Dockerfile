# Qualification provisioning only. Build from the staged public inputs, never a home directory.
FROM docker.io/library/python@sha256:1fe519ebd04989f9d6927bfa447fb0767110a1f5934c9fc95d6cfafbfc358c90 AS producer_python
FROM docker.io/library/python@sha256:5c4e5d0983f34ca2d2df8207dff8b447dc4910b7a3a89d7194f0c30ea04d1d50

COPY --from=producer_python /usr/local /opt/plumber-python
COPY uv-aarch64-unknown-linux-gnu.tar.gz /qualification-inputs/
ENV LD_LIBRARY_PATH=/opt/plumber-python/lib \
    UV_NO_CONFIG=1 UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy UV_NO_PROGRESS=1 \
    UV_INDEX_URL=https://pypi.org/simple
RUN cd /qualification-inputs \
    && printf '%s\n' '4bb69cf95ed13f23713bb7bc09f241896ea0c75b7c557e615a20604b82f9c403  uv-aarch64-unknown-linux-gnu.tar.gz' | sha256sum -c - \
    && tar -xzf uv-aarch64-unknown-linux-gnu.tar.gz --strip-components=1 -C /usr/local/bin uv-aarch64-unknown-linux-gnu/uv \
    && uv --version

COPY hermes /opt/hermes/source
WORKDIR /opt/hermes/source
RUN printf '%s\n' '16300cf807347b7fcfa3c19963f5fe950913fdb3e41e3c649ea724bc7dc997da  uv.lock' | sha256sum -c - \
    && UV_PROJECT_ENVIRONMENT=/opt/hermes/client uv sync --frozen --extra mcp --no-dev \
       --no-install-project --no-build --python /usr/local/bin/python3.14

COPY main /opt/plumber-source
WORKDIR /opt/plumber-source
RUN printf '%s\n' '6e28f42d2232a19c35dff9cb9378d949944d763147010b2fdb95e8f1e6e3579a  uv.lock' | sha256sum -c - \
    && UV_PROJECT_ENVIRONMENT=/opt/plumber-main uv sync --frozen --no-dev \
       --no-install-project --no-build --python /opt/plumber-python/bin/python3.13

COPY stable /qualification-inputs/stable
WORKDIR /qualification-inputs/stable
RUN printf '%s\n' \
    '1f30432ca26c140ea1934b19358b28e888aa926e942ed7b85c738d58673f686d  uv.lock' \
    'd3247aa1f4c2ea802c0bd94b180df61fef8d3f1faf62e0f3b920e483f74c4653  matryca_plumber-2.0.0-py3-none-any.whl' | sha256sum -c - \
    && UV_PROJECT_ENVIRONMENT=/opt/plumber-stable uv sync --frozen --no-dev \
       --no-install-project --no-build --python /opt/plumber-python/bin/python3.13 \
    && uv pip install --python /opt/plumber-stable/bin/python --no-deps --no-index --offline \
       ./matryca_plumber-2.0.0-py3-none-any.whl

WORKDIR /
