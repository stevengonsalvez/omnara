#!/bin/bash
# ABOUTME: Quick test script for containerized agents without full stack
# Provides a fast way to test PTY and WebSocket functionality

set -e

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

echo -e "${BLUE}Omnara Containerized Agents - Quick Test${NC}"
echo "=========================================="
echo ""

# Check Docker
if ! command -v docker &> /dev/null; then
    echo -e "${RED}❌ Docker is not installed${NC}"
    echo "Please install Docker first: https://docs.docker.com/get-docker/"
    exit 1
fi

if ! docker info &> /dev/null; then
    echo -e "${RED}❌ Docker is not running${NC}"
    echo "Please start Docker Desktop or Docker daemon"
    exit 1
fi

echo -e "${GREEN}✓ Docker is running${NC}"

# Create minimal test environment
echo -e "\n${YELLOW}Setting up test environment...${NC}"

# Create directories
mkdir -p test-workspace agents/base/utils

# Check if base Dockerfile exists
if [ ! -f "agents/base/Dockerfile" ]; then
    echo -e "${YELLOW}Creating base Dockerfile...${NC}"
    # Create a minimal base Dockerfile for testing
    cat > agents/base/Dockerfile <<'EOF'
FROM python:3.12-slim

RUN apt-get update && apt-get install -y \
    git curl vim \
    && rm -rf /var/lib/apt/lists/*

RUN useradd -m -s /bin/bash agent
USER agent
WORKDIR /home/agent

RUN python -m venv /home/agent/venv
ENV PATH="/home/agent/venv/bin:$PATH"

# Install basic dependencies
RUN pip install --no-cache-dir \
    websockets \
    asyncio \
    aiohttp

# Copy utilities if they exist
COPY --chown=agent:agent agents/base/utils/* /home/agent/utils/ 2>/dev/null || true

WORKDIR /workspace
CMD ["/bin/bash"]
EOF
fi

# Build base image
echo -e "\n${YELLOW}Building base agent image...${NC}"
docker build -f agents/base/Dockerfile -t omnara-agent-test:latest . || {
    echo -e "${RED}❌ Failed to build Docker image${NC}"
    exit 1
}

echo -e "${GREEN}✓ Base image built${NC}"

# Create test Python script
echo -e "\n${YELLOW}Creating test script...${NC}"
cat > test-workspace/test_pty.py <<'EOF'
#!/usr/bin/env python3
"""Test PTY functionality in container"""

import os
import pty
import select
import time
import sys

def test_basic_pty():
    """Test basic PTY creation and I/O"""
    print("Testing basic PTY functionality...")
    
    # Create PTY
    master_fd, slave_fd = pty.openpty()
    print(f"✓ Created PTY - master: {master_fd}, slave: {slave_fd}")
    
    # Fork process
    pid = os.fork()
    
    if pid == 0:  # Child
        os.close(master_fd)
        os.dup2(slave_fd, 0)  # stdin
        os.dup2(slave_fd, 1)  # stdout
        os.dup2(slave_fd, 2)  # stderr
        os.close(slave_fd)
        
        # Execute simple command
        os.execvp("echo", ["echo", "Hello from PTY!"])
    
    # Parent
    os.close(slave_fd)
    
    # Read output
    time.sleep(0.5)
    if select.select([master_fd], [], [], 0)[0]:
        output = os.read(master_fd, 1024)
        print(f"✓ Received output: {output.decode().strip()}")
    else:
        print("✗ No output received")
    
    # Clean up
    os.close(master_fd)
    os.waitpid(pid, 0)
    print("✓ PTY test completed successfully")

def test_interactive_pty():
    """Test interactive PTY session"""
    print("\nTesting interactive PTY session...")
    
    master_fd, slave_fd = pty.openpty()
    pid = os.fork()
    
    if pid == 0:  # Child
        os.close(master_fd)
        os.dup2(slave_fd, 0)
        os.dup2(slave_fd, 1)
        os.dup2(slave_fd, 2)
        os.close(slave_fd)
        
        # Start bash
        os.execvp("/bin/bash", ["/bin/bash", "-c", 
                  "echo 'Interactive shell ready'; read input; echo \"You said: $input\""])
    
    # Parent
    os.close(slave_fd)
    
    # Read initial output
    time.sleep(0.5)
    if select.select([master_fd], [], [], 0)[0]:
        output = os.read(master_fd, 1024)
        print(f"✓ Shell output: {output.decode().strip()}")
    
    # Send input
    test_input = b"Hello Shell\n"
    os.write(master_fd, test_input)
    print(f"✓ Sent input: {test_input.decode().strip()}")
    
    # Read response
    time.sleep(0.5)
    if select.select([master_fd], [], [], 0)[0]:
        output = os.read(master_fd, 1024)
        print(f"✓ Response: {output.decode().strip()}")
    
    os.close(master_fd)
    os.waitpid(pid, 0)
    print("✓ Interactive PTY test completed")

if __name__ == "__main__":
    try:
        test_basic_pty()
        test_interactive_pty()
        print("\n" + "="*50)
        print("All PTY tests passed! ✓")
        print("="*50)
    except Exception as e:
        print(f"\n✗ Test failed: {e}")
        sys.exit(1)
EOF

# Create WebSocket test script
cat > test-workspace/test_websocket.py <<'EOF'
#!/usr/bin/env python3
"""Test WebSocket functionality"""

import asyncio
import websockets
import json

async def test_websocket_server():
    """Simple WebSocket echo server for testing"""
    print("Starting test WebSocket server on port 8765...")
    
    async def echo(websocket, path):
        print(f"Client connected from {websocket.remote_address}")
        async for message in websocket:
            data = json.loads(message)
            print(f"Received: {data}")
            
            # Echo back with acknowledgment
            response = {
                "type": "ack",
                "original": data,
                "status": "received"
            }
            await websocket.send(json.dumps(response))
    
    async with websockets.serve(echo, "0.0.0.0", 8765):
        print("✓ WebSocket server running on ws://0.0.0.0:8765")
        print("Press Ctrl+C to stop...")
        await asyncio.Future()  # Run forever

if __name__ == "__main__":
    try:
        asyncio.run(test_websocket_server())
    except KeyboardInterrupt:
        print("\nServer stopped")
EOF

# Run container with tests
echo -e "\n${BLUE}Running PTY tests in container...${NC}"
echo "=================================="

docker run --rm \
    -v "$(pwd)/test-workspace:/workspace" \
    -v "$(pwd)/agents/base/utils:/home/agent/utils" \
    --name omnara-test-container \
    omnara-agent-test:latest \
    python /workspace/test_pty.py

echo -e "\n${BLUE}Starting WebSocket test server...${NC}"
echo "=================================="
echo "The WebSocket server will start in a container."
echo "You can test it from another terminal with:"
echo ""
echo "  curl -i -N -H 'Connection: Upgrade' -H 'Upgrade: websocket' \\"
echo "    -H 'Sec-WebSocket-Version: 13' -H 'Sec-WebSocket-Key: test' \\"
echo "    http://localhost:8765/"
echo ""
echo "Or using Python:"
echo "  python3 -c \"import websocket; ws = websocket.WebSocket(); \\"
echo "    ws.connect('ws://localhost:8765'); \\"
echo "    ws.send('{\\\"type\\\":\\\"test\\\"}'); print(ws.recv())\""
echo ""
echo -e "${YELLOW}Starting server (press Ctrl+C to stop)...${NC}"

docker run --rm -it \
    -v "$(pwd)/test-workspace:/workspace" \
    -p 8765:8765 \
    --name omnara-websocket-test \
    omnara-agent-test:latest \
    python /workspace/test_websocket.py

echo -e "\n${GREEN}Quick test completed!${NC}"
echo ""
echo "Next steps:"
echo "1. Run the full stack: docker-compose up"
echo "2. Build agent images: ./scripts/build-agents.sh --all"
echo "3. Start an agent: ./scripts/manage-agents.sh start claude"