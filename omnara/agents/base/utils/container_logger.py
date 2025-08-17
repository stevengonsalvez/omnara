#!/usr/bin/env python3
# ABOUTME: Centralized logging configuration for agent containers
# Provides structured logging with context about the agent and container

import os
import sys
import structlog
from pathlib import Path
from datetime import datetime

def configure_logging(agent_type: str = "base"):
    """Configure structured logging for agent containers."""
    
    # Get configuration from environment
    log_level = os.environ.get("OMNARA_LOG_LEVEL", "INFO")
    log_format = os.environ.get("OMNARA_LOG_FORMAT", "json")  # json or console
    
    # Configure processors
    processors = [
        structlog.stdlib.filter_by_level,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.stdlib.PositionalArgumentsFormatter(),
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
        structlog.processors.UnicodeDecoder(),
    ]
    
    # Add container context
    def add_container_context(logger, method_name, event_dict):
        """Add container-specific context to all log entries."""
        event_dict["agent_type"] = agent_type
        event_dict["container_id"] = os.environ.get("HOSTNAME", "unknown")
        event_dict["workspace"] = os.environ.get("OMNARA_WORKSPACE", "/workspace")
        if os.environ.get("OMNARA_AGENT_INSTANCE_ID"):
            event_dict["agent_instance_id"] = os.environ.get("OMNARA_AGENT_INSTANCE_ID")
        return event_dict
    
    processors.insert(0, add_container_context)
    
    # Choose renderer based on format
    if log_format == "json":
        processors.append(structlog.processors.JSONRenderer())
    else:
        processors.append(structlog.dev.ConsoleRenderer())
    
    # Configure structlog
    structlog.configure(
        processors=processors,
        context_class=dict,
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )
    
    # Set log level
    import logging
    logging.basicConfig(
        format="%(message)s",
        stream=sys.stdout,
        level=getattr(logging, log_level.upper()),
    )
    
    return structlog.get_logger()

def get_logger(name: str = None):
    """Get a configured logger instance."""
    logger = structlog.get_logger(name)
    return logger

# Auto-configure on import
if __name__ != "__main__":
    configure_logging()