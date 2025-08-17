# ABOUTME: Docker image for AMP AI agent with AMP CLI and wrapper
# Extends base agent image with AMP-specific tools and configuration

FROM omnara-agent-base:latest

# Switch to root for installations
USER root

# Install additional system dependencies for AMP
RUN apt-get update && apt-get install -y \
    jq \
    httpie \
    && rm -rf /var/lib/apt/lists/*

# Install AMP CLI
# Note: Replace with actual AMP installation method when available
RUN echo "Installing AMP CLI..." && \
    mkdir -p /usr/local/bin && \
    # Placeholder for actual AMP installation
    echo '#!/bin/bash\necho "AMP CLI placeholder - replace with actual AMP binary"' > /usr/local/bin/amp && \
    chmod +x /usr/local/bin/amp

# Create AMP cache and config directories
RUN mkdir -p /home/agent/.cache/amp/logs \
    /home/agent/.config/amp \
    && chown -R agent:agent /home/agent/.cache /home/agent/.config

# Switch back to agent user
USER agent
WORKDIR /home/agent

# Copy AMP-specific requirements
COPY --chown=agent:agent requirements-amp.txt /tmp/
RUN pip install --no-cache-dir -r /tmp/requirements-amp.txt

# Copy AMP wrapper and integration files
COPY --chown=agent:agent amp_wrapper.py /home/agent/
COPY --chown=agent:agent response_processor.py /home/agent/
COPY --chown=agent:agent config/ /home/agent/config/

# Create AMP-specific directories
RUN mkdir -p /home/agent/.omnara/amp_wrapper

# Environment variables for AMP
ENV AMP_LOG_FILE="/home/agent/.cache/amp/logs/cli.log"
ENV AMP_SETTINGS_FILE="/home/agent/.config/amp/settings.json"
ENV OMNARA_AGENT_TYPE="amp"
ENV OMNARA_WRAPPER_LOG_DIR="/home/agent/.omnara/amp_wrapper"

# Copy startup script
COPY --chown=agent:agent start_amp_agent.sh /home/agent/
RUN chmod +x /home/agent/start_amp_agent.sh

# Health check override for AMP agent
COPY --chown=agent:agent health_check_amp.py /home/agent/
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python /home/agent/health_check_amp.py || exit 1

# Default command to start AMP agent
CMD ["/home/agent/start_amp_agent.sh"]