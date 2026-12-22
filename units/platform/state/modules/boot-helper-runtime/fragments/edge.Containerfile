FROM ${PYTHON_BASE_IMAGE} AS python-runtime

# Only the tiny boot-contract helper package and the frozen root lockfile are
# copied into the runtime stage; the edge's recovery reader now lives in its own
# signed container image, so no recovery package, host package, check module,
# platform renderer or full tooling tree enters this stage or the final image.
COPY pyproject.toml uv.lock /src/
COPY units/boot-helper/pyproject.toml /src/units/boot-helper/pyproject.toml
COPY units/boot-helper/src/ /src/units/boot-helper/src/
WORKDIR /src
ENV UV_PROJECT_ENVIRONMENT=/usr/libexec/homelab/venv \
    UV_NO_PROGRESS=1
RUN --mount=type=cache,target=/root/.cache/uv \
    set -eux; \
    uv sync --frozen --package homelab-boot-helper --no-dev --no-editable \
      --python /usr/libexec/homelab/python/current/bin/python3.14; \
    test -x /usr/libexec/homelab/venv/bin/python; \
    /usr/libexec/homelab/venv/bin/python -c 'import homelab.boot_helper.cli, homelab.boot_helper.firewall, homelab.boot_helper.notify'; \
    test -d /usr/libexec/homelab/venv/lib/python3.14/site-packages/homelab/boot_helper; \
    test -z "$(find /usr/libexec/homelab/venv -name 'check*.py' -print -quit)"; \
    test ! -e /usr/libexec/homelab/venv/lib/python3.14/site-packages/homelab/tooling; \
    test ! -e /usr/libexec/homelab/venv/lib/python3.14/site-packages/homelab/recovery; \
    test ! -e /usr/libexec/homelab/venv/lib/python3.14/site-packages/homelab/edge
