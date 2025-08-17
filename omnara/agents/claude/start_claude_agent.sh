#!/bin/bash
# ABOUTME: Startup script for Claude agent container
# Handles initialization, environment setup, and launches the wrapper

set -e

echo "[INFO] Starting Claude agent container..."

# Check required environment variables
if [ -z "$OMNARA_API_KEY" ]; then
    echo "[ERROR] OMNARA_API_KEY is not set"
    exit 1
fi

# Initialize workspace if needed
if [ ! -d "$OMNARA_WORKSPACE" ]; then
    echo "[INFO] Creating workspace directory: $OMNARA_WORKSPACE"
    mkdir -p "$OMNARA_WORKSPACE"
fi

# Set up Claude configuration if provided via environment
if [ -n "$CLAUDE_CONFIG" ]; then
    echo "[INFO] Applying Claude configuration..."
    echo "$CLAUDE_CONFIG" > /home/agent/.claude/config.json
fi

# Check if we should start in interactive mode or wrapper mode
if [ "$CLAUDE_MODE" = "interactive" ]; then
    echo "[INFO] Starting Claude in interactive mode..."
    exec claude --project-dir "$OMNARA_WORKSPACE"
else
    echo "[INFO] Starting Claude wrapper for Omnara integration..."
    
    # Create log directory
    mkdir -p "$CLAUDE_WRAPPER_LOG_DIR"
    
    # Start the Python wrapper
    exec python /home/agent/claude_wrapper.py
fi