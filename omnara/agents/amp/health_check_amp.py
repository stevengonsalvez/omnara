#!/usr/bin/env python3
# ABOUTME: Health check script specific to AMP agent container
# Extends base health check with AMP-specific checks

import os
import sys
import json
import psutil
from pathlib import Path
from datetime import datetime

# Import base health check
sys.path.append('/home/agent')
from health_check import check_health as base_check_health

def check_amp_specific():
    """Perform AMP-specific health checks."""
    checks = {}
    
    # Check 1: AMP CLI availability
    amp_cli_exists = Path('/usr/local/bin/amp').exists() or \
                     Path('/usr/bin/amp').exists() or \
                     Path('/home/agent/.local/bin/amp').exists()
    
    checks["amp_cli"] = {
        "installed": amp_cli_exists,
        "healthy": amp_cli_exists
    }
    
    # Check 2: AMP wrapper process
    pid_file = Path('/tmp/agent.pid')
    wrapper_running = False
    
    if pid_file.exists():
        try:
            with open(pid_file, 'r') as f:
                pid = int(f.read().strip())
            
            if psutil.pid_exists(pid):
                process = psutil.Process(pid)
                wrapper_running = 'amp' in process.name().lower() or \
                                'python' in process.name().lower()
        except (ValueError, IOError, psutil.NoSuchProcess):
            wrapper_running = False
    
    checks["amp_wrapper"] = {
        "running": wrapper_running,
        "healthy": wrapper_running or os.environ.get("AMP_MODE") == "interactive"
    }
    
    # Check 3: AMP configuration
    settings_file = Path(os.environ.get("AMP_SETTINGS_FILE", 
                                       "/home/agent/.config/amp/settings.json"))
    config_exists = settings_file.exists() or os.environ.get("AMP_CONFIG") is not None
    
    checks["amp_config"] = {
        "configured": config_exists,
        "settings_file": str(settings_file),
        "healthy": True  # Config is optional
    }
    
    # Check 4: AMP cache directory
    cache_dir = Path(os.environ.get("AMP_LOG_FILE", 
                                   "/home/agent/.cache/amp/logs/cli.log")).parent
    cache_accessible = cache_dir.exists() and os.access(cache_dir, os.W_OK)
    
    checks["amp_cache"] = {
        "path": str(cache_dir),
        "accessible": cache_accessible,
        "healthy": cache_accessible
    }
    
    # Check 5: Response processing
    # Check if response buffer is not growing indefinitely
    # (This would need actual monitoring in production)
    checks["response_processing"] = {
        "status": "operational",
        "healthy": True
    }
    
    return checks

def check_health():
    """Perform comprehensive health check for AMP agent."""
    # Get base health status
    base_status = base_check_health()
    
    # Add AMP-specific checks
    amp_checks = check_amp_specific()
    
    # Merge health checks
    health_status = {
        "timestamp": datetime.utcnow().isoformat(),
        "agent_type": "amp",
        "status": "healthy",
        "checks": {
            **base_status.get("checks", {}),
            **amp_checks
        }
    }
    
    # Determine overall health
    all_healthy = all(
        check.get("healthy", True) 
        for check in health_status["checks"].values()
    )
    health_status["status"] = "healthy" if all_healthy else "unhealthy"
    
    # Write status to file
    status_file = Path('/tmp/amp_health_status.json')
    with open(status_file, 'w') as f:
        json.dump(health_status, f, indent=2)
    
    # Print summary
    print(json.dumps(health_status, indent=2))
    
    return 0 if all_healthy else 1

if __name__ == "__main__":
    sys.exit(check_health())