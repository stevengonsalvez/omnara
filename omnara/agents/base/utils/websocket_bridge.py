#!/usr/bin/env python3
# ABOUTME: WebSocket bridge for real-time PTY communication between containers and backend
# Provides bidirectional streaming of terminal I/O with proper message framing

import asyncio
import json
import base64
from typing import Optional, Dict, Any, Callable
from dataclasses import dataclass, asdict
from enum import Enum
import websockets
from websockets.server import WebSocketServerProtocol
from websockets.client import WebSocketClientProtocol
import logging

from pty_manager import PtyManager, AsyncPtyManager, OutputType, TerminalSize

logger = logging.getLogger(__name__)

class MessageType(Enum):
    """WebSocket message types."""
    # PTY control messages
    PTY_OUTPUT = "pty_output"
    PTY_INPUT = "pty_input"
    PTY_RESIZE = "pty_resize"
    
    # Session management
    SESSION_CREATE = "session_create"
    SESSION_CLOSE = "session_close"
    SESSION_ATTACH = "session_attach"
    SESSION_DETACH = "session_detach"
    
    # Agent messages
    AGENT_MESSAGE = "agent_message"
    USER_MESSAGE = "user_message"
    
    # Control messages
    HEARTBEAT = "heartbeat"
    ERROR = "error"
    ACK = "ack"

@dataclass
class WebSocketMessage:
    """Structure for WebSocket messages."""
    type: MessageType
    session_id: str
    payload: Dict[str, Any]
    sequence: Optional[int] = None
    timestamp: Optional[float] = None
    
    def to_json(self) -> str:
        """Convert to JSON string."""
        data = {
            "type": self.type.value,
            "session_id": self.session_id,
            "payload": self.payload
        }
        if self.sequence is not None:
            data["sequence"] = self.sequence
        if self.timestamp is not None:
            data["timestamp"] = self.timestamp
        return json.dumps(data)
    
    @classmethod
    def from_json(cls, data: str) -> 'WebSocketMessage':
        """Create from JSON string."""
        obj = json.loads(data)
        return cls(
            type=MessageType(obj["type"]),
            session_id=obj["session_id"],
            payload=obj["payload"],
            sequence=obj.get("sequence"),
            timestamp=obj.get("timestamp")
        )

class WebSocketPtyBridge:
    """Bridge between PTY sessions and WebSocket connections."""
    
    def __init__(self, pty_manager: AsyncPtyManager, host: str = "0.0.0.0", port: int = 8765):
        """Initialize WebSocket PTY bridge.
        
        Args:
            pty_manager: PTY manager instance
            host: WebSocket server host
            port: WebSocket server port
        """
        self.pty_manager = pty_manager
        self.host = host
        self.port = port
        
        # Track WebSocket connections per session
        self.session_connections: Dict[str, set] = {}
        
        # Message sequence tracking
        self.sequence_counters: Dict[str, int] = {}
        
        # Running tasks
        self.session_tasks: Dict[str, asyncio.Task] = {}
        
        # Message handlers
        self.message_handlers: Dict[MessageType, Callable] = {
            MessageType.PTY_INPUT: self._handle_pty_input,
            MessageType.PTY_RESIZE: self._handle_pty_resize,
            MessageType.SESSION_CREATE: self._handle_session_create,
            MessageType.SESSION_CLOSE: self._handle_session_close,
            MessageType.SESSION_ATTACH: self._handle_session_attach,
            MessageType.SESSION_DETACH: self._handle_session_detach,
            MessageType.USER_MESSAGE: self._handle_user_message,
            MessageType.HEARTBEAT: self._handle_heartbeat,
        }
    
    async def start_server(self):
        """Start the WebSocket server."""
        logger.info(f"Starting WebSocket PTY bridge on {self.host}:{self.port}")
        
        async with websockets.serve(
            self.handle_connection,
            self.host,
            self.port,
            ping_interval=30,
            ping_timeout=10
        ):
            await asyncio.Future()  # Run forever
    
    async def handle_connection(self, websocket: WebSocketServerProtocol, path: str):
        """Handle a new WebSocket connection.
        
        Args:
            websocket: WebSocket connection
            path: Connection path
        """
        logger.info(f"New connection from {websocket.remote_address}")
        
        try:
            async for message in websocket:
                await self.handle_message(websocket, message)
        except websockets.exceptions.ConnectionClosed:
            logger.info(f"Connection closed from {websocket.remote_address}")
        finally:
            # Clean up connection from all sessions
            await self._cleanup_connection(websocket)
    
    async def handle_message(self, websocket: WebSocketServerProtocol, message: str):
        """Handle incoming WebSocket message.
        
        Args:
            websocket: WebSocket connection
            message: Message string
        """
        try:
            msg = WebSocketMessage.from_json(message)
            
            # Get handler for message type
            handler = self.message_handlers.get(msg.type)
            if handler:
                await handler(websocket, msg)
            else:
                await self._send_error(websocket, msg.session_id, 
                                      f"Unknown message type: {msg.type}")
        
        except json.JSONDecodeError as e:
            await self._send_error(websocket, "", f"Invalid JSON: {e}")
        except Exception as e:
            logger.error(f"Error handling message: {e}")
            await self._send_error(websocket, "", f"Internal error: {e}")
    
    async def _handle_pty_input(self, websocket: WebSocketServerProtocol, msg: WebSocketMessage):
        """Handle PTY input from client.
        
        Args:
            websocket: WebSocket connection
            msg: Input message
        """
        session_id = msg.session_id
        data = base64.b64decode(msg.payload.get("data", ""))
        
        success = await self.pty_manager.write_to_session_async(session_id, data)
        
        if success:
            await self._send_ack(websocket, session_id, msg.sequence)
        else:
            await self._send_error(websocket, session_id, "Failed to write to PTY")
    
    async def _handle_pty_resize(self, websocket: WebSocketServerProtocol, msg: WebSocketMessage):
        """Handle terminal resize request.
        
        Args:
            websocket: WebSocket connection
            msg: Resize message
        """
        session_id = msg.session_id
        size = TerminalSize(
            rows=msg.payload.get("rows", 24),
            cols=msg.payload.get("cols", 80),
            xpixel=msg.payload.get("xpixel", 0),
            ypixel=msg.payload.get("ypixel", 0)
        )
        
        success = self.pty_manager.resize_terminal(session_id, size)
        
        if success:
            await self._send_ack(websocket, session_id, msg.sequence)
            # Notify all connected clients about resize
            await self._broadcast_to_session(session_id, WebSocketMessage(
                type=MessageType.PTY_RESIZE,
                session_id=session_id,
                payload={"rows": size.rows, "cols": size.cols}
            ))
        else:
            await self._send_error(websocket, session_id, "Failed to resize terminal")
    
    async def _handle_session_create(self, websocket: WebSocketServerProtocol, msg: WebSocketMessage):
        """Handle session creation request.
        
        Args:
            websocket: WebSocket connection
            msg: Create message
        """
        session_id = msg.session_id
        command = msg.payload.get("command", "/bin/bash")
        env = msg.payload.get("env", {})
        cwd = msg.payload.get("cwd", "/workspace")
        
        size = TerminalSize(
            rows=msg.payload.get("rows", 24),
            cols=msg.payload.get("cols", 80)
        )
        
        try:
            session = self.pty_manager.create_session(
                session_id=session_id,
                command=command,
                env=env,
                cwd=cwd,
                terminal_size=size
            )
            
            # Start output streaming task
            await self._start_session_streaming(session_id)
            
            # Add connection to session
            if session_id not in self.session_connections:
                self.session_connections[session_id] = set()
            self.session_connections[session_id].add(websocket)
            
            await self._send_ack(websocket, session_id, msg.sequence)
            
        except Exception as e:
            await self._send_error(websocket, session_id, f"Failed to create session: {e}")
    
    async def _handle_session_close(self, websocket: WebSocketServerProtocol, msg: WebSocketMessage):
        """Handle session close request.
        
        Args:
            websocket: WebSocket connection
            msg: Close message
        """
        session_id = msg.session_id
        
        # Stop streaming task
        if session_id in self.session_tasks:
            self.session_tasks[session_id].cancel()
            del self.session_tasks[session_id]
        
        # Close PTY session
        self.pty_manager.close_session(session_id)
        
        # Notify all connected clients
        await self._broadcast_to_session(session_id, WebSocketMessage(
            type=MessageType.SESSION_CLOSE,
            session_id=session_id,
            payload={}
        ))
        
        # Remove all connections
        if session_id in self.session_connections:
            del self.session_connections[session_id]
        
        await self._send_ack(websocket, session_id, msg.sequence)
    
    async def _handle_session_attach(self, websocket: WebSocketServerProtocol, msg: WebSocketMessage):
        """Handle session attach request.
        
        Args:
            websocket: WebSocket connection
            msg: Attach message
        """
        session_id = msg.session_id
        
        # Check if session exists
        session_state = self.pty_manager.get_session_state(session_id)
        if not session_state:
            await self._send_error(websocket, session_id, "Session not found")
            return
        
        # Add connection to session
        if session_id not in self.session_connections:
            self.session_connections[session_id] = set()
        self.session_connections[session_id].add(websocket)
        
        # Send current session state
        await websocket.send(WebSocketMessage(
            type=MessageType.SESSION_ATTACH,
            session_id=session_id,
            payload=session_state
        ).to_json())
        
        # Start streaming if not already running
        if session_id not in self.session_tasks:
            await self._start_session_streaming(session_id)
        
        await self._send_ack(websocket, session_id, msg.sequence)
    
    async def _handle_session_detach(self, websocket: WebSocketServerProtocol, msg: WebSocketMessage):
        """Handle session detach request.
        
        Args:
            websocket: WebSocket connection
            msg: Detach message
        """
        session_id = msg.session_id
        
        # Remove connection from session
        if session_id in self.session_connections:
            self.session_connections[session_id].discard(websocket)
            
            # If no more connections, optionally stop streaming
            if not self.session_connections[session_id]:
                # Keep session alive but stop streaming to save resources
                if session_id in self.session_tasks:
                    self.session_tasks[session_id].cancel()
                    del self.session_tasks[session_id]
        
        await self._send_ack(websocket, session_id, msg.sequence)
    
    async def _handle_user_message(self, websocket: WebSocketServerProtocol, msg: WebSocketMessage):
        """Handle user message (from web UI).
        
        Args:
            websocket: WebSocket connection
            msg: User message
        """
        session_id = msg.session_id
        content = msg.payload.get("content", "")
        
        # Convert to PTY input
        data = (content + "\n").encode('utf-8')
        success = await self.pty_manager.write_to_session_async(session_id, data)
        
        if success:
            # Broadcast to all connections watching this session
            await self._broadcast_to_session(session_id, msg)
            await self._send_ack(websocket, session_id, msg.sequence)
        else:
            await self._send_error(websocket, session_id, "Failed to send user message")
    
    async def _handle_heartbeat(self, websocket: WebSocketServerProtocol, msg: WebSocketMessage):
        """Handle heartbeat message.
        
        Args:
            websocket: WebSocket connection
            msg: Heartbeat message
        """
        await websocket.send(WebSocketMessage(
            type=MessageType.HEARTBEAT,
            session_id=msg.session_id,
            payload={"pong": True}
        ).to_json())
    
    async def _start_session_streaming(self, session_id: str):
        """Start streaming PTY output for a session.
        
        Args:
            session_id: Session identifier
        """
        if session_id in self.session_tasks:
            return  # Already streaming
        
        async def stream_task():
            """Task that streams PTY output to WebSocket clients."""
            try:
                async for data, output_type in self.pty_manager.stream_session_output(session_id):
                    # Get next sequence number
                    if session_id not in self.sequence_counters:
                        self.sequence_counters[session_id] = 0
                    sequence = self.sequence_counters[session_id]
                    self.sequence_counters[session_id] += 1
                    
                    # Create output message
                    message = WebSocketMessage(
                        type=MessageType.PTY_OUTPUT,
                        session_id=session_id,
                        payload={
                            "data": base64.b64encode(data).decode('utf-8'),
                            "type": output_type.value
                        },
                        sequence=sequence
                    )
                    
                    # Send to all connected clients
                    await self._broadcast_to_session(session_id, message)
                    
            except asyncio.CancelledError:
                logger.info(f"Streaming cancelled for session {session_id}")
            except Exception as e:
                logger.error(f"Error streaming session {session_id}: {e}")
        
        # Start the streaming task
        self.session_tasks[session_id] = asyncio.create_task(stream_task())
    
    async def _broadcast_to_session(self, session_id: str, message: WebSocketMessage):
        """Broadcast message to all connections watching a session.
        
        Args:
            session_id: Session identifier
            message: Message to broadcast
        """
        if session_id not in self.session_connections:
            return
        
        # Send to all connected clients
        disconnected = set()
        for websocket in self.session_connections[session_id]:
            try:
                await websocket.send(message.to_json())
            except websockets.exceptions.ConnectionClosed:
                disconnected.add(websocket)
        
        # Remove disconnected clients
        for websocket in disconnected:
            self.session_connections[session_id].discard(websocket)
    
    async def _send_ack(self, websocket: WebSocketServerProtocol, session_id: str, sequence: Optional[int]):
        """Send acknowledgment message.
        
        Args:
            websocket: WebSocket connection
            session_id: Session identifier
            sequence: Original message sequence number
        """
        await websocket.send(WebSocketMessage(
            type=MessageType.ACK,
            session_id=session_id,
            payload={"sequence": sequence}
        ).to_json())
    
    async def _send_error(self, websocket: WebSocketServerProtocol, session_id: str, error: str):
        """Send error message.
        
        Args:
            websocket: WebSocket connection
            session_id: Session identifier
            error: Error message
        """
        await websocket.send(WebSocketMessage(
            type=MessageType.ERROR,
            session_id=session_id,
            payload={"error": error}
        ).to_json())
    
    async def _cleanup_connection(self, websocket: WebSocketServerProtocol):
        """Clean up a disconnected WebSocket connection.
        
        Args:
            websocket: WebSocket connection
        """
        # Remove from all sessions
        for session_id, connections in self.session_connections.items():
            connections.discard(websocket)