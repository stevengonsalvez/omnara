#!/bin/bash
# ABOUTME: Startup script that runs the ACTUAL Claude CLI wrapped in PTY
# This is how we achieve the same PTY wrapping as the non-dockerized version

set -e

echo "[INFO] Starting Claude agent with PTY wrapper..."

# Check if Claude CLI is actually installed
if ! command -v claude &> /dev/null; then
    echo "[ERROR] Claude CLI is not installed!"
    echo "Please ensure @anthropic-ai/claude-cli is installed via npm"
    exit 1
fi

echo "[INFO] Found Claude CLI at: $(which claude)"

# Check required environment variables
if [ -z "$OMNARA_API_KEY" ]; then
    echo "[ERROR] OMNARA_API_KEY is not set"
    exit 1
fi

# Set up workspace
if [ ! -d "$OMNARA_WORKSPACE" ]; then
    echo "[INFO] Creating workspace directory: $OMNARA_WORKSPACE"
    mkdir -p "$OMNARA_WORKSPACE"
fi

cd "$OMNARA_WORKSPACE"

# Check if we should run in direct mode or wrapped mode
if [ "$CLAUDE_MODE" = "direct" ]; then
    echo "[INFO] Starting Claude CLI directly (no PTY wrapper)..."
    # This runs Claude directly without Omnara integration
    exec claude "$@"
else
    echo "[INFO] Starting Claude CLI with PTY wrapper for Omnara integration..."
    
    # This is the KEY part: We run the Python wrapper which:
    # 1. Creates a PTY using pty.fork()
    # 2. Runs the actual Claude CLI in the child process
    # 3. Handles I/O between the PTY and Omnara/WebSocket
    
    # The Python wrapper essentially does:
    # child_pid, master_fd = pty.fork()
    # if child_pid == 0:
    #     os.execvp("claude", ["claude", "--session-id", session_id])
    
    exec python /home/agent/claude_wrapper.py \
        --api-key "$OMNARA_API_KEY" \
        --base-url "${OMNARA_API_URL:-http://mcp-server:8080}" \
        "$@"
fi