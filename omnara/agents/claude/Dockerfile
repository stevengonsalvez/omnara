# ABOUTME: Docker image for Claude AI agent with Claude CLI and wrapper
# Extends base agent image with Claude-specific tools and configuration

FROM omnara-agent-base:latest

# Switch to root for installations
USER root

# Install additional system dependencies for Claude
RUN apt-get update && apt-get install -y \
    build-essential \
    libffi-dev \
    libssl-dev \
    python3-dev \
    nodejs \
    npm \
    && rm -rf /var/lib/apt/lists/*

# Install Claude CLI (assuming it's available via npm or needs to be downloaded)
# Note: Replace with actual Claude CLI installation method
RUN npm install -g @anthropic-ai/claude-cli || \
    (echo "Claude CLI installation placeholder - replace with actual installation" && \
     mkdir -p /usr/local/bin && \
     echo '#!/bin/bash\necho "Claude CLI placeholder"' > /usr/local/bin/claude && \
     chmod +x /usr/local/bin/claude)

# Switch back to agent user
USER agent
WORKDIR /home/agent

# Copy Claude-specific requirements
COPY --chown=agent:agent requirements-claude.txt /tmp/
RUN pip install --no-cache-dir -r /tmp/requirements-claude.txt

# Copy Claude wrapper and integration files
COPY --chown=agent:agent claude_wrapper.py /home/agent/
COPY --chown=agent:agent session_handler.py /home/agent/
COPY --chown=agent:agent config/ /home/agent/config/

# Create Claude configuration directories
RUN mkdir -p /home/agent/.claude/projects \
    /home/agent/.claude/logs \
    /home/agent/.omnara/claude_wrapper

# Environment variables for Claude
ENV CLAUDE_LOG_DIR="/home/agent/.claude/logs"
ENV CLAUDE_PROJECT_DIR="/workspace"
ENV OMNARA_AGENT_TYPE="claude"
ENV CLAUDE_WRAPPER_LOG_DIR="/home/agent/.omnara/claude_wrapper"

# Copy startup script
COPY --chown=agent:agent start_claude_agent.sh /home/agent/
RUN chmod +x /home/agent/start_claude_agent.sh

# Health check override for Claude agent
COPY --chown=agent:agent health_check_claude.py /home/agent/
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python /home/agent/health_check_claude.py || exit 1

# Default command to start Claude agent
CMD ["/home/agent/start_claude_agent.sh"]