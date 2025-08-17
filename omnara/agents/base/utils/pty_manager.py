#!/usr/bin/env python3
# ABOUTME: Advanced PTY management for containerized agents with proper terminal emulation
# Handles PTY creation, terminal control, session persistence, and real-time streaming

import os
import pty
import select
import signal
import struct
import fcntl
import termios
import tty
import json
import asyncio
import threading
from pathlib import Path
from typing import Optional, Callable, Dict, Any, Tuple
from dataclasses import dataclass
from enum import Enum

@dataclass
class TerminalSize:
    """Terminal size configuration."""
    rows: int = 24
    cols: int = 80
    xpixel: int = 0
    ypixel: int = 0

class OutputType(Enum):
    """Types of output from PTY."""
    STDOUT = "stdout"
    STDERR = "stderr"
    PROMPT = "prompt"
    CONTROL = "control"

class PtySession:
    """Represents a PTY session with state management."""
    
    def __init__(self, session_id: str):
        self.session_id = session_id
        self.master_fd: Optional[int] = None
        self.slave_fd: Optional[int] = None
        self.pid: Optional[int] = None
        self.terminal_size = TerminalSize()
        self.terminal_mode: Optional[list] = None
        self.scrollback_buffer: list = []
        self.max_scrollback = 10000
        self.is_active = False
        
    def to_dict(self) -> Dict[str, Any]:
        """Serialize session state."""
        return {
            "session_id": self.session_id,
            "pid": self.pid,
            "terminal_size": {
                "rows": self.terminal_size.rows,
                "cols": self.terminal_size.cols
            },
            "is_active": self.is_active,
            "scrollback_lines": len(self.scrollback_buffer)
        }

class PtyManager:
    """Advanced PTY manager with terminal emulation and session management."""
    
    def __init__(self, session_store_path: Optional[Path] = None):
        """Initialize PTY manager.
        
        Args:
            session_store_path: Path to store session state (defaults to /tmp)
        """
        self.session_store_path = session_store_path or Path("/tmp/pty_sessions")
        self.session_store_path.mkdir(parents=True, exist_ok=True)
        
        self.sessions: Dict[str, PtySession] = {}
        self.output_handlers: Dict[OutputType, list] = {
            OutputType.STDOUT: [],
            OutputType.STDERR: [],
            OutputType.PROMPT: [],
            OutputType.CONTROL: []
        }
        
        # Terminal control sequences patterns
        self.control_patterns = {
            'prompt': rb'[$#>]\s*$',  # Common prompt endings
            'ansi_escape': rb'\x1b\[[0-9;]*[a-zA-Z]',  # ANSI escape sequences
            'bell': rb'\x07',  # Terminal bell
            'clear': rb'\x1b\[2J',  # Clear screen
            'cursor_move': rb'\x1b\[\d+;\d+H',  # Cursor positioning
        }
        
    def create_session(self, 
                       session_id: str,
                       command: str,
                       env: Optional[Dict[str, str]] = None,
                       cwd: Optional[str] = None,
                       terminal_size: Optional[TerminalSize] = None) -> PtySession:
        """Create a new PTY session with a command.
        
        Args:
            session_id: Unique session identifier
            command: Command to execute in PTY
            env: Environment variables
            cwd: Working directory
            terminal_size: Initial terminal size
            
        Returns:
            Created PTY session
        """
        if session_id in self.sessions:
            raise ValueError(f"Session {session_id} already exists")
        
        session = PtySession(session_id)
        session.terminal_size = terminal_size or TerminalSize()
        
        # Create PTY with specific terminal size
        master_fd, slave_fd = pty.openpty()
        
        # Set terminal size
        self._set_terminal_size(slave_fd, session.terminal_size)
        
        # Configure terminal mode
        if os.isatty(slave_fd):
            # Save original terminal attributes
            session.terminal_mode = termios.tcgetattr(slave_fd)
            # Set raw mode for better control
            tty.setraw(slave_fd)
        
        # Fork and execute command
        pid = os.fork()
        
        if pid == 0:  # Child process
            os.close(master_fd)
            
            # Create new session and process group
            os.setsid()
            
            # Make slave PTY the controlling terminal
            fcntl.ioctl(slave_fd, termios.TIOCSCTTY, 0)
            
            # Duplicate slave to stdin/stdout/stderr
            os.dup2(slave_fd, 0)
            os.dup2(slave_fd, 1)
            os.dup2(slave_fd, 2)
            
            # Close original slave fd
            if slave_fd > 2:
                os.close(slave_fd)
            
            # Set environment
            if env:
                os.environ.update(env)
            
            # Change working directory
            if cwd:
                os.chdir(cwd)
            
            # Execute command
            os.execvp("/bin/sh", ["/bin/sh", "-c", command])
            
        # Parent process
        os.close(slave_fd)
        
        # Make master_fd non-blocking
        flags = fcntl.fcntl(master_fd, fcntl.F_GETFL)
        fcntl.fcntl(master_fd, fcntl.F_SETFL, flags | os.O_NONBLOCK)
        
        session.master_fd = master_fd
        session.slave_fd = None  # Closed in parent
        session.pid = pid
        session.is_active = True
        
        self.sessions[session_id] = session
        self._save_session_state(session)
        
        return session
    
    def write_to_session(self, session_id: str, data: bytes) -> bool:
        """Write data to a PTY session.
        
        Args:
            session_id: Session identifier
            data: Data to write
            
        Returns:
            True if successful
        """
        session = self.sessions.get(session_id)
        if not session or not session.is_active:
            return False
        
        try:
            os.write(session.master_fd, data)
            return True
        except (OSError, IOError):
            return False
    
    def read_from_session(self, 
                         session_id: str, 
                         timeout: float = 0.1) -> Optional[Tuple[bytes, OutputType]]:
        """Read data from a PTY session with output type detection.
        
        Args:
            session_id: Session identifier
            timeout: Read timeout in seconds
            
        Returns:
            Tuple of (data, output_type) or None
        """
        session = self.sessions.get(session_id)
        if not session or not session.is_active:
            return None
        
        try:
            # Check if data is available
            ready, _, _ = select.select([session.master_fd], [], [], timeout)
            if not ready:
                return None
            
            # Read available data
            data = os.read(session.master_fd, 4096)
            
            # Detect output type
            output_type = self._detect_output_type(data)
            
            # Add to scrollback buffer
            session.scrollback_buffer.append({
                "data": data.hex(),
                "type": output_type.value,
                "timestamp": os.time.time()
            })
            
            # Limit scrollback size
            if len(session.scrollback_buffer) > session.max_scrollback:
                session.scrollback_buffer = session.scrollback_buffer[-session.max_scrollback:]
            
            # Call registered handlers
            for handler in self.output_handlers[output_type]:
                handler(session_id, data, output_type)
            
            return data, output_type
            
        except (OSError, IOError):
            return None
    
    def resize_terminal(self, session_id: str, size: TerminalSize) -> bool:
        """Resize the terminal for a session.
        
        Args:
            session_id: Session identifier
            size: New terminal size
            
        Returns:
            True if successful
        """
        session = self.sessions.get(session_id)
        if not session or not session.is_active:
            return False
        
        try:
            # Send SIGWINCH to the process group
            os.kill(session.pid, signal.SIGWINCH)
            
            # Update terminal size via ioctl
            self._set_terminal_size(session.master_fd, size)
            
            session.terminal_size = size
            self._save_session_state(session)
            
            return True
        except (OSError, ProcessLookupError):
            return False
    
    def register_output_handler(self, 
                               output_type: OutputType,
                               handler: Callable[[str, bytes, OutputType], None]):
        """Register a handler for specific output types.
        
        Args:
            output_type: Type of output to handle
            handler: Callback function
        """
        self.output_handlers[output_type].append(handler)
    
    def get_session_state(self, session_id: str) -> Optional[Dict[str, Any]]:
        """Get current state of a session.
        
        Args:
            session_id: Session identifier
            
        Returns:
            Session state dictionary or None
        """
        session = self.sessions.get(session_id)
        if not session:
            return None
        
        return session.to_dict()
    
    def restore_session(self, session_id: str) -> Optional[PtySession]:
        """Restore a session from saved state.
        
        Args:
            session_id: Session identifier
            
        Returns:
            Restored session or None
        """
        state_file = self.session_store_path / f"{session_id}.json"
        if not state_file.exists():
            return None
        
        try:
            with open(state_file, 'r') as f:
                state = json.load(f)
            
            # Check if process is still running
            pid = state.get('pid')
            if pid:
                try:
                    os.kill(pid, 0)  # Check if process exists
                except ProcessLookupError:
                    return None  # Process no longer exists
            
            # Recreate session object
            session = PtySession(session_id)
            session.pid = pid
            session.terminal_size = TerminalSize(
                rows=state['terminal_size']['rows'],
                cols=state['terminal_size']['cols']
            )
            
            # Try to reattach to PTY (this is complex and may not always work)
            # In practice, might need to use screen/tmux for true session persistence
            
            self.sessions[session_id] = session
            return session
            
        except (json.JSONDecodeError, KeyError):
            return None
    
    def close_session(self, session_id: str):
        """Close a PTY session.
        
        Args:
            session_id: Session identifier
        """
        session = self.sessions.get(session_id)
        if not session:
            return
        
        session.is_active = False
        
        # Terminate the process
        if session.pid:
            try:
                os.kill(session.pid, signal.SIGTERM)
                os.waitpid(session.pid, 0)
            except (OSError, ProcessLookupError):
                pass
        
        # Close file descriptors
        if session.master_fd:
            try:
                os.close(session.master_fd)
            except OSError:
                pass
        
        # Remove session
        del self.sessions[session_id]
        
        # Remove state file
        state_file = self.session_store_path / f"{session_id}.json"
        if state_file.exists():
            state_file.unlink()
    
    def _set_terminal_size(self, fd: int, size: TerminalSize):
        """Set terminal size using ioctl.
        
        Args:
            fd: File descriptor
            size: Terminal size
        """
        winsize = struct.pack('HHHH', 
                             size.rows, size.cols,
                             size.xpixel, size.ypixel)
        fcntl.ioctl(fd, termios.TIOCSWINSZ, winsize)
    
    def _detect_output_type(self, data: bytes) -> OutputType:
        """Detect the type of output based on content.
        
        Args:
            data: Output data
            
        Returns:
            Detected output type
        """
        import re
        
        # Check for control sequences
        if re.search(self.control_patterns['ansi_escape'], data):
            return OutputType.CONTROL
        
        # Check for prompt patterns
        if re.search(self.control_patterns['prompt'], data):
            return OutputType.PROMPT
        
        # Default to stdout
        # (In practice, would need more sophisticated detection)
        return OutputType.STDOUT
    
    def _save_session_state(self, session: PtySession):
        """Save session state to disk.
        
        Args:
            session: Session to save
        """
        state_file = self.session_store_path / f"{session.session_id}.json"
        with open(state_file, 'w') as f:
            json.dump(session.to_dict(), f, indent=2)


class AsyncPtyManager(PtyManager):
    """Async version of PTY manager for better integration with async frameworks."""
    
    async def read_from_session_async(self,
                                     session_id: str,
                                     timeout: float = 0.1) -> Optional[Tuple[bytes, OutputType]]:
        """Async version of read_from_session."""
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, self.read_from_session, session_id, timeout)
    
    async def write_to_session_async(self, session_id: str, data: bytes) -> bool:
        """Async version of write_to_session."""
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, self.write_to_session, session_id, data)
    
    async def stream_session_output(self, session_id: str):
        """Async generator that streams session output.
        
        Yields:
            Tuples of (data, output_type)
        """
        while True:
            result = await self.read_from_session_async(session_id, 0.1)
            if result:
                yield result
            else:
                await asyncio.sleep(0.01)  # Small delay to prevent busy loop