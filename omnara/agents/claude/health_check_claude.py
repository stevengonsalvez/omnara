#!/usr/bin/env python3
# ABOUTME: Health check script specific to Claude agent container
# Extends base health check with Claude-specific checks

import os
import sys
import json
import psutil
from pathlib import Path
from datetime import datetime

# Import base health check
sys.path.append('/home/agent')
from health_check import check_health as base_check_health

def check_claude_specific():
    """Perform Claude-specific health checks."""
    checks = {}
    
    # Check 1: Claude CLI availability
    claude_cli_exists = Path('/usr/local/bin/claude').exists() or \
                        Path('/usr/bin/claude').exists() or \
                        Path('/home/agent/.local/bin/claude').exists()
    
    checks["claude_cli"] = {
        "installed": claude_cli_exists,
        "healthy": claude_cli_exists
    }
    
    # Check 2: Claude wrapper process
    pid_file = Path('/tmp/agent.pid')
    wrapper_running = False
    
    if pid_file.exists():
        try:
            with open(pid_file, 'r') as f:
                pid = int(f.read().strip())
            
            if psutil.pid_exists(pid):
                process = psutil.Process(pid)
                wrapper_running = 'claude' in process.name().lower() or \
                                'python' in process.name().lower()
        except (ValueError, IOError, psutil.NoSuchProcess):
            wrapper_running = False
    
    checks["claude_wrapper"] = {
        "running": wrapper_running,
        "healthy": wrapper_running or os.environ.get("CLAUDE_MODE") == "interactive"
    }
    
    # Check 3: Claude configuration
    config_exists = Path('/home/agent/.claude/config.json').exists() or \
                   os.environ.get("CLAUDE_CONFIG") is not None
    
    checks["claude_config"] = {
        "configured": config_exists,
        "healthy": True  # Config is optional
    }
    
    # Check 4: Workspace accessibility for Claude
    workspace_path = Path(os.environ.get("OMNARA_WORKSPACE", "/workspace"))
    workspace_writable = False
    
    if workspace_path.exists():
        test_file = workspace_path / '.claude_health_check'
        try:
            test_file.touch()
            test_file.unlink()
            workspace_writable = True
        except Exception:
            workspace_writable = False
    
    checks["workspace_writable"] = {
        "path": str(workspace_path),
        "writable": workspace_writable,
        "healthy": workspace_writable
    }
    
    return checks

def check_health():
    """Perform comprehensive health check for Claude agent."""
    # Get base health status
    base_status = base_check_health()
    
    # Add Claude-specific checks
    claude_checks = check_claude_specific()
    
    # Merge health checks
    health_status = {
        "timestamp": datetime.utcnow().isoformat(),
        "agent_type": "claude",
        "status": "healthy",
        "checks": {
            **base_status.get("checks", {}),
            **claude_checks
        }
    }
    
    # Determine overall health
    all_healthy = all(
        check.get("healthy", True) 
        for check in health_status["checks"].values()
    )
    health_status["status"] = "healthy" if all_healthy else "unhealthy"
    
    # Write status to file
    status_file = Path('/tmp/claude_health_status.json')
    with open(status_file, 'w') as f:
        json.dump(health_status, f, indent=2)
    
    # Print summary
    print(json.dumps(health_status, indent=2))
    
    return 0 if all_healthy else 1

if __name__ == "__main__":
    sys.exit(check_health())