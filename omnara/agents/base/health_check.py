#!/usr/bin/env python3
# ABOUTME: Health check endpoint for agent containers
# Returns 0 if healthy, 1 if unhealthy

import os
import sys
import json
import psutil
from pathlib import Path
from datetime import datetime

def check_health():
    """Perform health checks for the agent container."""
    health_status = {
        "timestamp": datetime.utcnow().isoformat(),
        "status": "healthy",
        "checks": {}
    }
    
    # Check 1: Memory usage
    memory = psutil.virtual_memory()
    health_status["checks"]["memory"] = {
        "used_percent": memory.percent,
        "available_gb": memory.available / (1024**3),
        "healthy": memory.percent < 90
    }
    
    # Check 2: Disk space
    disk = psutil.disk_usage('/workspace')
    health_status["checks"]["disk"] = {
        "used_percent": disk.percent,
        "available_gb": disk.free / (1024**3),
        "healthy": disk.percent < 90
    }
    
    # Check 3: Omnara API key presence
    api_key_present = bool(os.environ.get('OMNARA_API_KEY'))
    health_status["checks"]["api_key"] = {
        "present": api_key_present,
        "healthy": api_key_present
    }
    
    # Check 4: Workspace accessibility
    workspace_path = Path(os.environ.get('OMNARA_WORKSPACE', '/workspace'))
    workspace_accessible = workspace_path.exists() and workspace_path.is_dir()
    health_status["checks"]["workspace"] = {
        "path": str(workspace_path),
        "accessible": workspace_accessible,
        "healthy": workspace_accessible
    }
    
    # Check 5: Process check (agent-specific, override in derived containers)
    agent_process_file = Path('/tmp/agent.pid')
    if agent_process_file.exists():
        try:
            with open(agent_process_file, 'r') as f:
                pid = int(f.read().strip())
            process_running = psutil.pid_exists(pid)
        except (ValueError, IOError):
            process_running = False
    else:
        # No PID file is okay for base container
        process_running = True
    
    health_status["checks"]["agent_process"] = {
        "running": process_running,
        "healthy": process_running
    }
    
    # Determine overall health
    all_healthy = all(check.get("healthy", True) for check in health_status["checks"].values())
    health_status["status"] = "healthy" if all_healthy else "unhealthy"
    
    # Write status to file for debugging
    status_file = Path('/tmp/health_status.json')
    with open(status_file, 'w') as f:
        json.dump(health_status, f, indent=2)
    
    # Print summary
    print(json.dumps(health_status, indent=2))
    
    return 0 if all_healthy else 1

if __name__ == "__main__":
    sys.exit(check_health())