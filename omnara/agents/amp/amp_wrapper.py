#!/usr/bin/env python3
# ABOUTME: Containerized AMP wrapper for Omnara integration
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
from collections import deque
from pathlib import Path
from typing import Optional, List, Dict, Any

from omnara.sdk.async_client import AsyncOmnaraClient
from omnara.sdk.client import OmnaraClient
from omnara.sdk.exceptions import AuthenticationError, APIError

# Import container utilities
sys.path.append('/home/agent/utils')
from container_logger import get_logger
from workspace_manager import WorkspaceManager

# Initialize logger
logger = get_logger("amp_wrapper")

# ANSI escape code regex for stripping
ANSI_ESCAPE = re.compile(r"\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])")

# Terminal patterns for AMP
PATTERNS = {
    "thinking_start": r"Thinking\.{3,}",
    "thinking_end": r"I\s+(need to|will|should|can)",
    "user_prompt_box": r"╭─+╮.*?╰─+╯",
    "welcome": r"Welcome to [Aa][Mm][Pp]",
    "processing": r"Running inference",
    "error": r"Error:|Failed|Cannot|Unable",
    "prompt_ready": r"╭─",
}

class ContainerizedAmpWrapper:
    """AMP wrapper adapted for container execution."""
    
    def __init__(self):
        """Initialize the containerized AMP wrapper."""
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
        
        # AMP process management
        self.amp_process = None
        self.master_fd = None
        self.monitor_thread = None
        self.should_stop = threading.Event()
        
        # Response processing
        self.response_buffer = deque(maxlen=1000)
        self.inference_started = False
        self.last_message_id = None
        
        logger.info("AMP wrapper initialized", 
                   workspace=str(self.workspace.workspace_path),
                   api_url=self.base_url)
    
    def strip_ansi(self, text: str) -> str:
        """Remove ANSI escape codes from text."""
        return ANSI_ESCAPE.sub('', text)
    
    def start_amp_process(self, command: Optional[str] = None):
        """Start the AMP CLI process with PTY."""
        # Default command if not provided
        if not command:
            command = f"amp --project {self.workspace.workspace_path}"
        
        logger.info("Starting AMP process", command=command)
        
        # Create PTY for AMP
        self.master_fd, slave_fd = pty.openpty()
        
        # Configure terminal settings
        if sys.stdin.isatty():
            old_tty = termios.tcgetattr(sys.stdin)
            tty.setraw(sys.stdin.fileno())
        
        # Start AMP process
        self.amp_process = subprocess.Popen(
            command,
            shell=True,
            stdin=slave_fd,
            stdout=slave_fd,
            stderr=slave_fd,
            preexec_fn=os.setsid,
            cwd=str(self.workspace.workspace_path),
            env={**os.environ, "TERM": "xterm-256color"}
        )
        
        os.close(slave_fd)
        
        # Write PID for health checks
        with open('/tmp/agent.pid', 'w') as f:
            f.write(str(self.amp_process.pid))
        
        logger.info("AMP process started", pid=self.amp_process.pid)
    
    def monitor_amp_output(self):
        """Monitor AMP's output and send to Omnara."""
        while not self.should_stop.is_set():
            try:
                # Check for output from AMP
                if self.master_fd and select.select([self.master_fd], [], [], 0.1)[0]:
                    output = os.read(self.master_fd, 4096).decode('utf-8', errors='ignore')
                    
                    if output:
                        # Process output
                        self.process_amp_output(output)
                        
                        # Echo to container logs for debugging
                        sys.stdout.write(output)
                        sys.stdout.flush()
                
                # Check for messages from Omnara
                self.check_omnara_messages()
                
                # Check if response is complete
                if self.inference_started and self._is_response_complete():
                    self.send_buffered_response()
                
            except Exception as e:
                logger.error("Error in monitor loop", error=str(e))
                time.sleep(0.1)
    
    def process_amp_output(self, output: str):
        """Process AMP's output for pattern detection and buffering."""
        clean_output = self.strip_ansi(output)
        
        # Check if AMP started processing
        if "Running inference" in clean_output:
            if not self.inference_started:
                logger.info("AMP started processing")
                self.inference_started = True
                self.response_buffer.clear()
                
                # Send status to Omnara
                self.omnara_client_sync.send_agent_message(
                    agent_instance_id=self.agent_instance_id,
                    content="AMP is processing your request...",
                    tools_used=[]
                )
        
        # Buffer output if inference has started
        if self.inference_started:
            self.response_buffer.append(output)
            logger.debug("Buffering output", size=len(output))
    
    def _is_response_complete(self) -> bool:
        """Detect if AMP has finished generating response."""
        if not self.response_buffer:
            return False
        
        # Check for prompt ready pattern (new prompt box)
        recent_output = ''.join(list(self.response_buffer)[-5:])
        clean_recent = self.strip_ansi(recent_output)
        
        # AMP shows a new prompt when ready for input
        if re.search(PATTERNS["prompt_ready"], clean_recent):
            return True
        
        # Check for timeout (no new output for 3 seconds)
        # This would need timestamp tracking in real implementation
        
        return False
    
    def send_buffered_response(self):
        """Send the buffered response to Omnara."""
        if not self.response_buffer:
            return
        
        # Combine buffered output
        full_response = ''.join(self.response_buffer)
        clean_response = self.strip_ansi(full_response)
        
        # Extract meaningful content (remove prompts, etc.)
        content = self._extract_response_content(clean_response)
        
        if content:
            try:
                self.omnara_client_sync.send_agent_message(
                    agent_instance_id=self.agent_instance_id,
                    content=content,
                    tools_used=self._extract_tools_used(content)
                )
                logger.info("Sent response to Omnara", length=len(content))
            except Exception as e:
                logger.error("Failed to send response to Omnara", error=str(e))
        
        # Reset for next response
        self.response_buffer.clear()
        self.inference_started = False
    
    def _extract_response_content(self, text: str) -> str:
        """Extract the actual response content from AMP output."""
        # Remove thinking patterns
        text = re.sub(PATTERNS["thinking_start"], "", text)
        
        # Remove prompt boxes
        text = re.sub(PATTERNS["user_prompt_box"], "", text, flags=re.DOTALL)
        
        # Remove system messages
        text = re.sub(r"Running inference.*?\n", "", text)
        text = re.sub(r"Welcome to.*?\n", "", text)
        
        # Clean up whitespace
        lines = [line.strip() for line in text.split('\n')]
        lines = [line for line in lines if line]
        
        return '\n'.join(lines)
    
    def _extract_tools_used(self, content: str) -> List[str]:
        """Extract tool usage from AMP's response."""
        tools = []
        
        # Common tool patterns in AMP responses
        tool_patterns = [
            r'Using (\w+) tool',
            r'Running (\w+)',
            r'Executing (\w+)',
            r'\[(\w+)\]'  # Tool indicators in brackets
        ]
        
        for pattern in tool_patterns:
            matches = re.findall(pattern, content, re.IGNORECASE)
            tools.extend(matches)
        
        return list(set(tools))
    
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
        """Handle a message from Omnara by sending it to AMP."""
        logger.info("Received message from Omnara", 
                   message_id=message.id,
                   sender=message.sender_type)
        
        if message.sender_type == "USER" and self.master_fd:
            # Send user message to AMP
            input_text = message.content + "\n"
            os.write(self.master_fd, input_text.encode('utf-8'))
            logger.info("Sent user message to AMP")
    
    def run(self):
        """Main run loop for the containerized AMP wrapper."""
        try:
            # Register signal handlers
            signal.signal(signal.SIGTERM, self._handle_shutdown)
            signal.signal(signal.SIGINT, self._handle_shutdown)
            
            # Start AMP process
            self.start_amp_process()
            
            # Start monitoring in a thread
            self.monitor_thread = threading.Thread(target=self.monitor_amp_output)
            self.monitor_thread.start()
            
            # Keep main thread alive
            while not self.should_stop.is_set():
                time.sleep(1)
                
                # Check if AMP process is still alive
                if self.amp_process and self.amp_process.poll() is not None:
                    logger.warning("AMP process terminated", 
                                 returncode=self.amp_process.returncode)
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
        logger.info("Cleaning up AMP wrapper")
        
        # Stop monitoring
        self.should_stop.set()
        if self.monitor_thread:
            self.monitor_thread.join(timeout=5)
        
        # Terminate AMP process
        if self.amp_process:
            self.amp_process.terminate()
            try:
                self.amp_process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.amp_process.kill()
        
        # Close file descriptors
        if self.master_fd:
            os.close(self.master_fd)
        
        # Close Omnara clients
        if self.omnara_client_sync:
            self.omnara_client_sync.close()
        
        # Restore terminal settings if needed
        if sys.stdin.isatty():
            try:
                termios.tcsetattr(sys.stdin, termios.TCSADRAIN, old_tty)
            except:
                pass
        
        logger.info("Cleanup complete")


if __name__ == "__main__":
    wrapper = ContainerizedAmpWrapper()
    wrapper.run()