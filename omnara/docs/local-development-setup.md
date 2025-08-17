# Local Development Setup Guide

## Overview

This guide will help you set up the complete Omnara stack locally for testing containerized agents. The system includes:
- **Backend API** (FastAPI) - Web dashboard API with Supabase auth
- **MCP Server** (FastAPI + MCP) - Agent communication server
- **Agent Containers** - Dockerized AI agents (Claude, AMP)
- **PostgreSQL** - Database
- **Supabase** - Authentication (can use local or cloud)

## Quick Start (Minimal Setup)

If you want to test just the containerized agents without the full stack:

```bash
# 1. Build base agent image
cd omnara
./scripts/build-agents.sh --base

# 2. Set up minimal environment
cat > .env.minimal <<EOF
# Use mock API key for testing
OMNARA_API_KEY=test-api-key-123
WORKSPACE_PATH=$(pwd)/test-workspace
JWT_PUBLIC_KEY="-----BEGIN PUBLIC KEY-----
MIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKCAQEA1234...
-----END PUBLIC KEY-----"
JWT_PRIVATE_KEY="-----BEGIN RSA PRIVATE KEY-----
MIIEpAIBAAKCAQEA1234...
-----END RSA PRIVATE KEY-----"
EOF

# 3. Create test workspace
mkdir -p test-workspace

# 4. Run agent in standalone mode
docker run -it \
  -v $(pwd)/test-workspace:/workspace \
  -e OMNARA_API_KEY=test-api-key-123 \
  -e CLAUDE_MODE=interactive \
  omnara-agent-base:latest \
  /bin/bash

# Inside container, you can test PTY manager
python -c "
from utils.pty_manager import PtyManager
pm = PtyManager()
session = pm.create_session('test', 'echo Hello World')
print(pm.read_from_session('test'))
"
```

## Full Stack Setup

### Prerequisites

1. **Install required tools**:
   ```bash
   # macOS
   brew install docker docker-compose postgresql redis npm

   # Ubuntu/Debian
   sudo apt update
   sudo apt install docker.io docker-compose postgresql redis npm

   # Verify installations
   docker --version
   docker-compose --version
   psql --version
   npm --version
   ```

2. **Clone the repository**:
   ```bash
   git clone https://github.com/omnara/omnara.git
   cd omnara
   ```

### Step 1: Set Up Supabase (Choose One Option)

#### Option A: Local Supabase (Recommended for Development)

```bash
# 1. Install Supabase CLI
npm install -g supabase

# 2. Initialize local Supabase
supabase init

# 3. Start local Supabase
supabase start

# This will output your local credentials:
# API URL: http://localhost:54321
# anon key: eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...
# service_role key: eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...
# Database URL: postgresql://postgres:postgres@localhost:54322/postgres
```

#### Option B: Cloud Supabase

1. Create account at https://supabase.com
2. Create new project
3. Go to Settings → API
4. Copy the `URL`, `anon public key`, and `service role key`

### Step 2: Configure Environment

Create `.env` file in project root:

```bash
cat > .env <<EOF
# Database (use local or cloud)
DATABASE_URL=postgresql://agent_user:agent_password@localhost:5432/agent_dashboard
DEVELOPMENT_DB_URL=postgresql://agent_user:agent_password@localhost:5432/agent_dashboard

# Supabase (from Step 1)
SUPABASE_URL=http://localhost:54321  # or your cloud URL
SUPABASE_ANON_KEY=your-anon-key-here
SUPABASE_SERVICE_ROLE_KEY=your-service-role-key-here

# JWT Keys for Agent Auth (generate these)
JWT_PRIVATE_KEY="-----BEGIN RSA PRIVATE KEY-----
$(openssl genrsa 2048 | sed 's/^/  /')
-----END RSA PRIVATE KEY-----"

JWT_PUBLIC_KEY="-----BEGIN PUBLIC KEY-----
$(openssl rsa -in <(echo "$JWT_PRIVATE_KEY") -pubout 2>/dev/null | sed 's/^/  /')
-----END PUBLIC KEY-----"

# Agent Configuration
CLAUDE_AGENT_API_KEY=test-claude-key
AMP_AGENT_API_KEY=test-amp-key
WORKSPACE_PATH=$(pwd)/workspace

# Optional
LOG_LEVEL=DEBUG
FRONTEND_URLS=["http://localhost:3000", "http://localhost:3001"]
EOF
```

Or use the helper script:

```bash
# Generate JWT keys automatically
python scripts/generate_jwt_keys.py >> .env
```

### Step 3: Start the Infrastructure

```bash
# 1. Start database and initialize
docker-compose up -d postgres
sleep 5  # Wait for postgres to be ready

# 2. Run database migrations
cd shared
alembic upgrade head
cd ..

# 3. Start MCP server and backend
docker-compose up -d mcp-server backend

# 4. Verify services are running
docker-compose ps
```

### Step 4: Build and Start Agent Containers

```bash
# 1. Build all agent images
./scripts/build-agents.sh --all

# 2. Start agents with docker-compose
docker-compose -f docker-compose.yml -f docker-compose.agents.yml up -d agent-claude

# Or use the management script
./scripts/manage-agents.sh start claude -w $(pwd)/workspace -k test-api-key
```

### Step 5: Test the Setup

#### A. Test Agent Container Health

```bash
# Check agent status
./scripts/manage-agents.sh status

# Check health endpoint
docker exec omnara-agent-claude python /home/agent/health_check_claude.py

# View agent logs
./scripts/manage-agents.sh logs claude
```

#### B. Test PTY Communication

```python
# Test PTY directly in container
docker exec -it omnara-agent-claude python

# Inside Python:
from utils.pty_manager import PtyManager
from utils.websocket_bridge import WebSocketPtyBridge

# Create PTY session
pm = PtyManager()
session = pm.create_session(
    session_id="test-1",
    command="echo 'Hello from PTY'",
    cwd="/workspace"
)

# Read output
import time
time.sleep(0.5)
data, output_type = pm.read_from_session("test-1")
print(f"Output: {data.decode()}")
print(f"Type: {output_type}")
```

#### C. Test WebSocket Communication

```python
# In one terminal, start WebSocket server in agent container
docker exec -it omnara-agent-claude python -c "
import asyncio
from utils.pty_manager import AsyncPtyManager
from utils.websocket_bridge import WebSocketPtyBridge

async def main():
    pm = AsyncPtyManager()
    bridge = WebSocketPtyBridge(pm, port=8765)
    print('Starting WebSocket server on port 8765...')
    await bridge.start_server()

asyncio.run(main())
"

# In another terminal, test WebSocket client
pip install websocket-client
python -c "
import websocket
import json
import base64

ws = websocket.WebSocket()
ws.connect('ws://localhost:8765')

# Create session
msg = {
    'type': 'session_create',
    'session_id': 'test-ws-1',
    'payload': {
        'command': '/bin/bash',
        'rows': 24,
        'cols': 80
    }
}
ws.send(json.dumps(msg))
print('Response:', ws.recv())

# Send input
msg = {
    'type': 'pty_input',
    'session_id': 'test-ws-1',
    'payload': {
        'data': base64.b64encode(b'echo Hello WebSocket\n').decode()
    }
}
ws.send(json.dumps(msg))

# Receive output
for i in range(5):
    response = ws.recv()
    data = json.loads(response)
    if data['type'] == 'pty_output':
        output = base64.b64decode(data['payload']['data'])
        print('Output:', output.decode())

ws.close()
"
```

#### D. Test API Endpoints

```bash
# Test backend health
curl http://localhost:8000/health

# Test MCP server health  
curl http://localhost:8080/health

# Test agent authentication (will fail without valid token)
curl -X POST http://localhost:8080/api/v1/sessions/start \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer test-api-key" \
  -d '{"agent_type": "claude"}'

# Create API key for testing
python -c "
from servers.fastapi_server.auth import create_api_key
import jwt

# Create a test API key
private_key = open('.env').read()  # Get from .env
token = jwt.encode(
    {'client_id': 'test-user', 'iat': datetime.utcnow()},
    private_key,
    algorithm='RS256'
)
print(f'API Key: {token}')
"
```

### Step 6: Test with Mock Claude/AMP

Since you may not have actual Claude/AMP CLIs, create mock versions:

```bash
# Create mock Claude CLI
cat > agents/claude/mock_claude.sh <<'EOF'
#!/bin/bash
echo "Welcome to Mock Claude CLI"
echo "Project: $1"
while true; do
    read -p "You: " input
    echo "Claude: I received: $input"
    if [[ "$input" == "exit" ]]; then
        break
    fi
done
EOF
chmod +x agents/claude/mock_claude.sh

# Update Claude Dockerfile to use mock
sed -i 's|exec claude|exec /home/agent/mock_claude.sh|' agents/claude/start_claude_agent.sh

# Rebuild and test
./scripts/build-agents.sh --claude
./scripts/manage-agents.sh restart claude
```

## Testing Scenarios

### 1. Basic PTY Test
```bash
# Start agent and check PTY is working
docker exec -it omnara-agent-claude bash
ps aux  # Should see the agent process
```

### 2. End-to-End Message Flow
```python
# Simulate the full flow
# 1. User sends message via API
# 2. Agent receives via WebSocket
# 3. Agent processes and responds
# 4. Response sent back via API
```

### 3. Session Persistence Test
```bash
# Create session, disconnect, reconnect
./scripts/manage-agents.sh start claude
# Note the session ID
./scripts/manage-agents.sh stop claude
./scripts/manage-agents.sh start claude
# Session should be restored
```

## What's Included vs What's Not

### ✅ What's Included (Backend/Infrastructure):

1. **Backend API** (`backend/`):
   - User authentication via Supabase
   - Dashboard API endpoints
   - Agent management APIs
   - Database queries

2. **MCP Server** (`servers/`):
   - Agent communication endpoints
   - Message queuing
   - Session management
   - JWT authentication for agents

3. **Agent Containers** (`agents/`):
   - PTY management
   - WebSocket communication
   - Session persistence
   - Health checks

4. **Database** (`shared/`):
   - PostgreSQL schemas
   - Alembic migrations
   - SQLAlchemy models

### ❌ What's NOT Included:

1. **Frontend Dashboard**:
   - No React/Vue frontend included
   - You'd need to build a web UI that connects to the backend API
   - WebSocket client for real-time terminal display

2. **Actual AI CLIs**:
   - Claude CLI is not included (proprietary)
   - AMP CLI is not included
   - You need to install these separately or use mocks

3. **Production Infrastructure**:
   - No Kubernetes manifests
   - No cloud deployment scripts
   - No monitoring/logging stack

## Troubleshooting

### Common Issues

1. **Database Connection Failed**:
   ```bash
   # Check postgres is running
   docker-compose ps postgres
   
   # Check logs
   docker-compose logs postgres
   
   # Test connection
   psql postgresql://agent_user:agent_password@localhost:5432/agent_dashboard
   ```

2. **WebSocket Connection Refused**:
   ```bash
   # Check if port is exposed
   docker ps | grep agent-claude
   
   # Check WebSocket server is running
   docker exec omnara-agent-claude ps aux | grep python
   ```

3. **PTY Permission Denied**:
   ```bash
   # Check user permissions in container
   docker exec omnara-agent-claude id
   
   # Should show: uid=1000(agent) gid=1000(agent)
   ```

4. **Supabase Auth Issues**:
   ```bash
   # Verify Supabase is running
   supabase status
   
   # Check environment variables
   docker exec omnara-backend env | grep SUPABASE
   ```

## Development Workflow

```bash
# 1. Make changes to agent code
vim agents/claude/claude_wrapper.py

# 2. Rebuild agent image
./scripts/build-agents.sh --claude

# 3. Restart agent
./scripts/manage-agents.sh restart claude

# 4. Watch logs
./scripts/manage-agents.sh logs claude

# 5. Test changes
docker exec -it omnara-agent-claude python -c "your test code"
```

## Next Steps

1. **Build a Frontend**: Create a web UI to interact with the agents
2. **Implement Real Claude/AMP**: Install actual CLIs in containers
3. **Add Monitoring**: Set up Prometheus/Grafana for observability
4. **Deploy to Cloud**: Use Kubernetes or Docker Swarm for production

This setup gives you a complete backend infrastructure for testing containerized AI agents with PTY support and real-time communication!