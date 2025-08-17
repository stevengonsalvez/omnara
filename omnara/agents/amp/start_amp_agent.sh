#!/bin/bash
# ABOUTME: Startup script for AMP agent container
# Handles initialization, environment setup, and launches the wrapper

set -e

echo "[INFO] Starting AMP agent container..."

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

# Set up AMP configuration if provided via environment
if [ -n "$AMP_CONFIG" ]; then
    echo "[INFO] Applying AMP configuration..."
    echo "$AMP_CONFIG" > "$AMP_SETTINGS_FILE"
fi

# Initialize AMP cache directory
mkdir -p "$(dirname "$AMP_LOG_FILE")"

# Check if we should start in interactive mode or wrapper mode
if [ "$AMP_MODE" = "interactive" ]; then
    echo "[INFO] Starting AMP in interactive mode..."
    exec amp --project "$OMNARA_WORKSPACE"
else
    echo "[INFO] Starting AMP wrapper for Omnara integration..."
    
    # Create log directory
    mkdir -p "$OMNARA_WRAPPER_LOG_DIR"
    
    # Start the Python wrapper
    exec python /home/agent/amp_wrapper.py
fi