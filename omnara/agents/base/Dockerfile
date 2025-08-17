# ABOUTME: Base Docker image for all Omnara AI agents with common dependencies
# This provides the foundation layer that specific agent types build upon

FROM python:3.12-slim

# Install system dependencies
RUN apt-get update && apt-get install -y \
    git \
    curl \
    wget \
    openssh-client \
    gnupg \
    ca-certificates \
    sudo \
    procps \
    net-tools \
    vim \
    && rm -rf /var/lib/apt/lists/*

# Create non-root user for agent execution
RUN groupadd -g 1000 agent && \
    useradd -u 1000 -g agent -m -s /bin/bash agent && \
    echo "agent ALL=(ALL) NOPASSWD: ALL" >> /etc/sudoers

# Set up workspace directory
RUN mkdir -p /workspace /home/agent/.omnara && \
    chown -R agent:agent /workspace /home/agent

# Switch to agent user
USER agent
WORKDIR /home/agent

# Set up Python virtual environment
RUN python -m venv /home/agent/venv
ENV PATH="/home/agent/venv/bin:$PATH"
ENV VIRTUAL_ENV="/home/agent/venv"

# Install Omnara SDK and common Python dependencies
COPY --chown=agent:agent requirements-base.txt /tmp/
RUN pip install --no-cache-dir -U pip setuptools wheel && \
    pip install --no-cache-dir -r /tmp/requirements-base.txt

# Copy health check script
COPY --chown=agent:agent health_check.py /home/agent/

# Copy common utilities
COPY --chown=agent:agent utils/ /home/agent/utils/

# Environment variables for Omnara configuration
ENV OMNARA_API_URL="http://mcp-server:8080"
ENV OMNARA_WORKSPACE="/workspace"
ENV OMNARA_LOG_LEVEL="INFO"
ENV PYTHONUNBUFFERED=1

# Health check endpoint
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
    CMD python /home/agent/health_check.py || exit 1

# Default command (will be overridden by specific agent types)
CMD ["python", "-c", "print('Base agent container started. Override CMD in derived images.')"]