FROM docker.io/library/debian:trixie-slim AS base

ARG QUARTO_VERSION=1.11.9
ARG QUARTO_SHA256=9d037baa3b38ffac7217edca1d2e53760b0fab4d5749220740a32056e03a1530

RUN apt-get update \
	&& apt-get install -y --no-install-recommends python3 python3-venv curl ca-certificates \
	&& curl -fsSL -o /tmp/quarto.tar.gz \
		"https://github.com/quarto-dev/quarto-cli/releases/download/v${QUARTO_VERSION}/quarto-${QUARTO_VERSION}-linux-amd64.tar.gz" \
	&& echo "${QUARTO_SHA256}  /tmp/quarto.tar.gz" | sha256sum --check --strict \
	&& mkdir -p /opt/quarto \
	&& tar -xzf /tmp/quarto.tar.gz -C /opt/quarto --strip-components=1 \
	&& ln -s /opt/quarto/bin/quarto /usr/local/bin/quarto \
	&& rm /tmp/quarto.tar.gz \
	&& apt-get purge -y curl \
	&& apt-get autoremove -y \
	&& rm -rf /var/lib/apt/lists/*

COPY requirements.lock /opt/experiment-report/
RUN python3 -m venv /opt/venv \
	&& /opt/venv/bin/pip install --no-cache-dir --require-hashes -r /opt/experiment-report/requirements.lock
COPY pyproject.toml /opt/experiment-report/
COPY experiment_report /opt/experiment-report/experiment_report
RUN /opt/venv/bin/pip install --no-cache-dir --no-deps /opt/experiment-report

# Caches go to /tmp so the tool also runs with a read-only image file system.
ENV PATH=/opt/venv/bin:$PATH \
	MPLCONFIGDIR=/tmp/matplotlib \
	XDG_CACHE_HOME=/tmp/cache \
	XDG_DATA_HOME=/tmp/data \
	DENO_DIR=/tmp/deno

FROM base AS test
RUN /opt/venv/bin/pip install --no-cache-dir "pytest>=8.3"
COPY tests /opt/experiment-report/tests
WORKDIR /opt/experiment-report
CMD ["pytest", "-q", "-p", "no:cacheprovider"]

FROM base AS discovery
RUN mkdir -p /app/workdir /input /output
WORKDIR /app/workdir
CMD ["/bin/bash"]
