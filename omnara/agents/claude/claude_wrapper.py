#!/usr/bin/env python3
# ABOUTME: Containerized Claude wrapper for Omnara integration
# Adapted from the host-based wrapper to run within Docker container

import asyncio
import json
import os
import pty
import re
import select
import signal
import subprocess
import sys
import termios
import threading
import time
import tty
from pathlib import Path
from typing import Optional, Dict, Any

from omnara.sdk.async_client import AsyncOmnaraClient
from omnara.sdk.client import OmnaraClient
from omnara.sdk.exceptions import AuthenticationError, APIError

# Import container utilities
sys.path.append('/home/agent/utils')
from container_logger import get_logger
from workspace_manager import WorkspaceManager

# Initialize logger
logger = get_logger("claude_wrapper")

class ContainerizedClaudeWrapper:
    """Claude wrapper adapted for container execution."""
    
    def __init__(self):
        """Initialize the containerized Claude wrapper."""
        self.api_key = os.environ.get("OMNARA_API_KEY")
        if not self.api_key:
            raise ValueError("OMNARA_API_KEY environment variable is required")
        
        self.base_url = os.environ.get("OMNARA_API_URL", "http://mcp-server:8080")
        self.workspace = WorkspaceManager()
        self.agent_instance_id = os.environ.get("OMNARA_AGENT_INSTANCE_ID")
        
        # Initialize Omnara clients
        self.omnara_client_sync = OmnaraClient(
            api_key=self.api_key,
            base_url=self.base_url
        )
        self.omnara_client_async = None  # Will be initialized in async context
        
        # Claude process management
        self.claude_process = None
        self.master_fd = None
        self.monitor_thread = None
        self.should_stop = threading.Event()
        
        # Message tracking
        self.last_message_id = None
        self.message_buffer = []
        
        logger.info("Claude wrapper initialized", 
                   workspace=str(self.workspace.workspace_path),
                   api_url=self.base_url)
    
    def start_claude_process(self, command: Optional[str] = None):
        """Start the Claude CLI process with PTY."""
        # Default command if not provided
        if not command:
            command = f"claude --project-dir {self.workspace.workspace_path}"
        
        logger.info("Starting Claude process", command=command)
        
        # Create PTY for Claude
        self.master_fd, slave_fd = pty.openpty()
        
        # Start Claude process
        self.claude_process = subprocess.Popen(
            command,
            shell=True,
            stdin=slave_fd,
            stdout=slave_fd,
            stderr=slave_fd,
            preexec_fn=os.setsid,
            cwd=str(self.workspace.workspace_path)
        )
        
        os.close(slave_fd)
        
        # Write PID for health checks
        with open('/tmp/agent.pid', 'w') as f:
            f.write(str(self.claude_process.pid))
        
        logger.info("Claude process started", pid=self.claude_process.pid)
    
    def monitor_claude_output(self):
        """Monitor Claude's output and send to Omnara."""
        while not self.should_stop.is_set():
            try:
                # Check for output from Claude
                if self.master_fd and select.select([self.master_fd], [], [], 0.1)[0]:
                    output = os.read(self.master_fd, 4096).decode('utf-8', errors='ignore')
                    
                    if output:
                        # Process and send to Omnara
                        self.process_claude_output(output)
                        
                        # Echo to container logs
                        sys.stdout.write(output)
                        sys.stdout.flush()
                
                # Check for messages from Omnara
                self.check_omnara_messages()
                
            except Exception as e:
                logger.error("Error in monitor loop", error=str(e))
                time.sleep(0.1)
    
    def process_claude_output(self, output: str):
        """Process Claude's output and send relevant parts to Omnara."""
        # Buffer output for message detection
        self.message_buffer.append(output)
        
        # Simple heuristic: if we see a complete response pattern
        if self._is_complete_message():
            full_message = ''.join(self.message_buffer)
            self.message_buffer = []
            
            # Send to Omnara
            try:
                self.omnara_client_sync.send_agent_message(
                    agent_instance_id=self.agent_instance_id,
                    content=full_message,
                    tools_used=self._extract_tools_used(full_message)
                )
                logger.info("Sent message to Omnara", length=len(full_message))
            except Exception as e:
                logger.error("Failed to send message to Omnara", error=str(e))
    
    def check_omnara_messages(self):
        """Check for new messages from Omnara."""
        try:
            response = self.omnara_client_sync.get_pending_messages(
                agent_instance_id=self.agent_instance_id,
                last_message_id=self.last_message_id
            )
            
            if response and response.messages:
                for message in response.messages:
                    self.handle_omnara_message(message)
                    self.last_message_id = message.id
                    
        except Exception as e:
            logger.error("Failed to check Omnara messages", error=str(e))
    
    def handle_omnara_message(self, message):
        """Handle a message from Omnara by sending it to Claude."""
        logger.info("Received message from Omnara", 
                   message_id=message.id,
                   sender=message.sender_type)
        
        if message.sender_type == "USER" and self.master_fd:
            # Send user message to Claude
            input_text = message.content + "\n"
            os.write(self.master_fd, input_text.encode('utf-8'))
            logger.info("Sent user message to Claude")
    
    def _is_complete_message(self) -> bool:
        """Heuristic to detect if we have a complete message."""
        # This is simplified - real implementation would be more sophisticated
        full_text = ''.join(self.message_buffer)
        return len(full_text) > 100 and full_text.count('\n') > 2
    
    def _extract_tools_used(self, message: str) -> list:
        """Extract tool names from Claude's message."""
        # Simple pattern matching for tool usage
        tools = []
        tool_patterns = [
            r'Using (\w+) tool',
            r'<tool>(\w+)</tool>',
            r'Tool: (\w+)'
        ]
        
        for pattern in tool_patterns:
            matches = re.findall(pattern, message, re.IGNORECASE)
            tools.extend(matches)
        
        return list(set(tools))
    
    def run(self):
        """Main run loop for the containerized Claude wrapper."""
        try:
            # Register signal handlers
            signal.signal(signal.SIGTERM, self._handle_shutdown)
            signal.signal(signal.SIGINT, self._handle_shutdown)
            
            # Start Claude process
            self.start_claude_process()
            
            # Start monitoring in a thread
            self.monitor_thread = threading.Thread(target=self.monitor_claude_output)
            self.monitor_thread.start()
            
            # Keep main thread alive
            while not self.should_stop.is_set():
                time.sleep(1)
                
                # Check if Claude process is still alive
                if self.claude_process and self.claude_process.poll() is not None:
                    logger.warning("Claude process terminated", 
                                 returncode=self.claude_process.returncode)
                    break
            
        except Exception as e:
            logger.error("Fatal error in wrapper", error=str(e))
        finally:
            self.cleanup()
    
    def _handle_shutdown(self, signum, frame):
        """Handle shutdown signals gracefully."""
        logger.info("Received shutdown signal", signal=signum)
        self.should_stop.set()
    
    def cleanup(self):
        """Clean up resources."""
        logger.info("Cleaning up Claude wrapper")
        
        # Stop monitoring
        self.should_stop.set()
        if self.monitor_thread:
            self.monitor_thread.join(timeout=5)
        
        # Terminate Claude process
        if self.claude_process:
            self.claude_process.terminate()
            try:
                self.claude_process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.claude_process.kill()
        
        # Close file descriptors
        if self.master_fd:
            os.close(self.master_fd)
        
        # Close Omnara clients
        if self.omnara_client_sync:
            self.omnara_client_sync.close()
        
        logger.info("Cleanup complete")


if __name__ == "__main__":
    wrapper = ContainerizedClaudeWrapper()
    wrapper.run()