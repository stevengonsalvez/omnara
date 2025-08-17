# Containerized AI Agents Migration Guide

## Overview

This guide helps you migrate from running Omnara AI agents as host processes to running them in Docker containers. Containerization provides better isolation, portability, and resource management while maintaining full functionality.

## Table of Contents

1. [Prerequisites](#prerequisites)
2. [Quick Start](#quick-start)
3. [Migration Steps](#migration-steps)
4. [Configuration](#configuration)
5. [Troubleshooting](#troubleshooting)
6. [Advanced Usage](#advanced-usage)

## Prerequisites

- Docker 20.10+ and Docker Compose 2.0+
- Omnara API key (obtain from dashboard)
- Workspace directory with your projects
- (Optional) Existing agent configurations

## Quick Start

For new users who want to get started quickly:

```bash
# 1. Clone the repository
git clone https://github.com/omnara/omnara.git
cd omnara

# 2. Build agent images
./scripts/build-agents.sh --all

# 3. Start a Claude agent with your project
WORKSPACE_PATH=/path/to/your/project \
CLAUDE_AGENT_API_KEY=your_api_key \
./scripts/manage-agents.sh start claude

# 4. View agent logs
./scripts/manage-agents.sh logs claude
```

## Migration Steps

### Step 1: Backup Existing Configuration

If you have existing agents running on the host:

```bash
# Backup Claude configuration
cp -r ~/.claude ~/.claude.backup

# Backup AMP configuration  
cp -r ~/.config/amp ~/.config.amp.backup
cp -r ~/.cache/amp ~/.cache.amp.backup

# Note your current workspace paths
echo "Current workspaces:"
ls -la ~/projects/  # or wherever you keep your projects
```

### Step 2: Build Agent Container Images

Build the base image and agent-specific images:

```bash
# Build all agent images
./scripts/build-agents.sh --all

# Or build specific agents
./scripts/build-agents.sh --base --claude
./scripts/build-agents.sh --amp
```

For production deployments with a registry:

```bash
./scripts/build-agents.sh --all \
  --registry your-registry.com \
  --tag v1.0.0 \
  --push
```

### Step 3: Configure Environment

Create a `.env` file in the project root:

```bash
# Omnara Configuration
CLAUDE_AGENT_API_KEY=your_claude_api_key
AMP_AGENT_API_KEY=your_amp_api_key

# Workspace Configuration
WORKSPACE_PATH=/absolute/path/to/your/projects

# Optional: Agent Instance IDs (if continuing existing sessions)
CLAUDE_AGENT_INSTANCE_ID=existing_instance_id
AMP_AGENT_INSTANCE_ID=existing_instance_id

# Optional: Logging
LOG_LEVEL=INFO
```

### Step 4: Start Containerized Agents

Using the management script:

```bash
# Start Claude agent
./scripts/manage-agents.sh start claude \
  -w /path/to/project \
  -k your_api_key

# Start AMP agent
./scripts/manage-agents.sh start amp \
  -w /path/to/project \
  -k your_api_key
```

Using Docker Compose directly:

```bash
# Start all services including agents
docker-compose -f docker-compose.yml -f docker-compose.agents.yml up

# Start specific agent
docker-compose -f docker-compose.yml -f docker-compose.agents.yml \
  --profile agents --profile claude up agent-claude
```

### Step 5: Verify Migration

Check that agents are running correctly:

```bash
# Check status
./scripts/manage-agents.sh status

# Check health
docker exec omnara-agent-claude python /home/agent/health_check_claude.py

# View logs
docker logs omnara-agent-claude

# Test interaction
docker exec -it omnara-agent-claude /bin/bash
# Inside container:
python -c "from omnara.sdk.client import OmnaraClient; print('SDK loaded')"
```

### Step 6: Migrate Existing Sessions (Optional)

If you have active agent sessions to preserve:

```bash
# 1. Export session data from host agent
cat ~/.omnara/claude_wrapper/session.json > claude_session.json

# 2. Import into container
docker cp claude_session.json omnara-agent-claude:/home/agent/.omnara/session.json

# 3. Restart agent to load session
./scripts/manage-agents.sh restart claude
```

## Configuration

### Workspace Mounting

Workspaces are mounted as volumes to provide file access:

```yaml
volumes:
  # Mount specific project
  - /home/user/my-project:/workspace
  
  # Mount multiple projects
  - /home/user/projects:/workspace/projects
  - /home/user/documents:/workspace/docs:ro  # read-only
```

### API Keys and Authentication

API keys can be provided via:

1. Environment variables:
   ```bash
   export CLAUDE_AGENT_API_KEY=your_key
   ```

2. Docker secrets (production):
   ```yaml
   secrets:
     claude_api_key:
       external: true
   ```

3. Direct in docker-compose:
   ```yaml
   environment:
     OMNARA_API_KEY: ${CLAUDE_AGENT_API_KEY}
   ```

### Persistent Storage

Agent configurations and logs persist in named volumes:

```bash
# List volumes
docker volume ls | grep omnara

# Inspect volume
docker volume inspect omnara-claude-config

# Backup volume
docker run --rm -v omnara-claude-config:/data \
  -v $(pwd):/backup alpine \
  tar czf /backup/claude-config.tar.gz /data
```

### Network Configuration

Agents communicate with Omnara servers via Docker network:

```yaml
networks:
  omnara-network:
    driver: bridge
    ipam:
      config:
        - subnet: 172.20.0.0/16
```

For external tool access:

```bash
# Allow agent to access host services
docker run --network host omnara-agent-claude

# Or use host.docker.internal on Mac/Windows
```

## Troubleshooting

### Common Issues

#### 1. Agent Can't Access Workspace

**Problem**: "Permission denied" or "No such file or directory"

**Solution**:
```bash
# Check mount path
docker exec omnara-agent-claude ls -la /workspace

# Fix permissions
sudo chown -R 1000:1000 /path/to/workspace
```

#### 2. API Authentication Fails

**Problem**: "Authentication required" or "Invalid API key"

**Solution**:
```bash
# Verify API key is set
docker exec omnara-agent-claude env | grep OMNARA_API_KEY

# Test API connection
docker exec omnara-agent-claude curl http://mcp-server:8080/health
```

#### 3. Container Exits Immediately

**Problem**: Container starts then stops

**Solution**:
```bash
# Check logs
docker logs omnara-agent-claude

# Run in foreground for debugging
./scripts/manage-agents.sh start claude --foreground
```

#### 4. High Memory/CPU Usage

**Problem**: Container consuming too many resources

**Solution**:
```yaml
# Add resource limits in docker-compose.yml
services:
  agent-claude:
    deploy:
      resources:
        limits:
          cpus: '2.0'
          memory: 4G
        reservations:
          memory: 2G
```

### Debug Mode

Enable debug logging:

```bash
# Set log level
OMNARA_LOG_LEVEL=DEBUG ./scripts/manage-agents.sh start claude

# Interactive shell in container
docker exec -it omnara-agent-claude /bin/bash

# Check health status
cat /tmp/health_status.json
```

## Advanced Usage

### Custom Agent Development

Create your own agent type:

1. Copy template:
   ```bash
   cp -r agents/custom-template agents/my-agent
   ```

2. Modify Dockerfile:
   ```dockerfile
   FROM omnara-agent-base:latest
   
   # Install your agent CLI/tools
   RUN pip install my-agent-cli
   
   # Copy wrapper
   COPY --chown=agent:agent my_wrapper.py /home/agent/
   
   CMD ["python", "/home/agent/my_wrapper.py"]
   ```

3. Build and run:
   ```bash
   docker build -t omnara-agent-myagent agents/my-agent
   docker run -e OMNARA_API_KEY=key omnara-agent-myagent
   ```

### Kubernetes Deployment

Deploy agents to Kubernetes:

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: claude-agent
spec:
  replicas: 3
  selector:
    matchLabels:
      app: claude-agent
  template:
    metadata:
      labels:
        app: claude-agent
    spec:
      containers:
      - name: claude
        image: your-registry/omnara-agent-claude:v1.0.0
        env:
        - name: OMNARA_API_KEY
          valueFrom:
            secretKeyRef:
              name: omnara-secrets
              key: claude-api-key
        volumeMounts:
        - name: workspace
          mountPath: /workspace
      volumes:
      - name: workspace
        persistentVolumeClaim:
          claimName: agent-workspace-pvc
```

### Monitoring and Observability

Set up monitoring:

```yaml
# Add Prometheus metrics endpoint
services:
  agent-claude:
    ports:
      - "9090:9090"  # Metrics port
```

```bash
# View metrics
curl http://localhost:9090/metrics

# Check health endpoint
curl http://localhost:9090/health
```

### CI/CD Integration

Automate agent deployment:

```yaml
# .github/workflows/deploy-agents.yml
name: Deploy Agents
on:
  push:
    branches: [main]
    paths:
      - 'agents/**'

jobs:
  build-and-deploy:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v2
      
      - name: Build agents
        run: |
          ./scripts/build-agents.sh --all \
            --registry ghcr.io/${{ github.repository }} \
            --tag ${{ github.sha }}
      
      - name: Deploy to production
        run: |
          kubectl set image deployment/claude-agent \
            claude=ghcr.io/${{ github.repository }}/omnara-agent-claude:${{ github.sha }}
```

## Best Practices

1. **Security**
   - Never hardcode API keys in Dockerfiles
   - Use read-only mounts where possible
   - Run agents as non-root user (default)
   - Regularly update base images

2. **Performance**
   - Use bind mounts for large workspaces
   - Enable BuildKit for faster builds
   - Use multi-stage builds to reduce image size
   - Cache dependencies in separate layers

3. **Reliability**
   - Always specify image tags (not `latest` in production)
   - Use health checks
   - Implement proper shutdown handling
   - Set resource limits

4. **Development**
   - Use docker-compose for local development
   - Mount source code for live reloading
   - Use separate configurations for dev/prod
   - Keep logs for debugging

## Rollback Procedure

If you need to revert to host-based agents:

```bash
# 1. Stop containerized agents
./scripts/manage-agents.sh stop claude
./scripts/manage-agents.sh stop amp

# 2. Restore host configurations
cp -r ~/.claude.backup ~/.claude
cp -r ~/.config.amp.backup ~/.config/amp

# 3. Restart host agents
claude --project /path/to/project
amp --project /path/to/project
```

## Support

For issues or questions:
- GitHub Issues: https://github.com/omnara/omnara/issues
- Documentation: https://docs.omnara.ai
- Discord: https://discord.gg/omnara