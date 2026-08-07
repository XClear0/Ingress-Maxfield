FROM python:3.12-slim-bookworm

LABEL org.opencontainers.image.source="https://github.com/XClear0/maxfield"
LABEL org.opencontainers.image.licenses="GPL-3.0-or-later"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

RUN apt-get update \
    && apt-get install --yes --no-install-recommends gifsicle \
    && rm -rf /var/lib/apt/lists/*

# Copy only the files required to install the application.
COPY pyproject.toml constraints.txt README.md LICENSE.md ./
COPY maxfield ./maxfield

RUN python -m pip install --constraint constraints.txt . \
    && maxfield-plan --version

COPY example/example_portals.txt ./example/example_portals.txt

ENTRYPOINT ["maxfield-plan"]
CMD ["--help"]
