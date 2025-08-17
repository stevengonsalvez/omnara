# Containerized Agents Architecture - PTY and Communication

## Overview

The containerized agents use a sophisticated PTY (pseudo-terminal) management system with WebSocket-based real-time communication. Each agent container wraps the CLI tool (Claude, AMP, etc.) in a PTY and streams the I/O through WebSockets to the backend.

## Architecture Diagram

```
┌─────────────────────────────────────────────────────────────────────┐
│                           User Browser                               │
│  ┌──────────────────────────────────────────────────────────────┐  │
│  │                    Omnara Web Dashboard                       │  │
│  └────────────────────────────────────────────────────────────┬─┘  │
└───────────────────────────────┬─────────────────────────────────────┘
                                │ HTTPS/WSS
                                ▼
┌───────────────────────────────────────────────────────────────────────┐
│                         Backend Container                              │
│  ┌──────────────────────────────────────────────────────────────┐    │
│  │  FastAPI Backend (port 8000)                                  │    │
│  │  - User authentication (Supabase)                             │    │
│  │  - Dashboard API                                              │    │
│  │  - WebSocket proxy to agents                                  │    │
│  └──────────────────────────────────────────────────────────────┘    │
└───────────────────────────────────────────────────────────────────────┘
                                │
                                │ WebSocket
                                ▼
┌───────────────────────────────────────────────────────────────────────┐
│                      Agent Container (e.g., Claude)                    │
│                                                                        │
│  ┌──────────────────────────────────────────────────────────────┐    │
│  │              WebSocket PTY Bridge (port 8765)                 │    │
│  │  - Manages WebSocket connections                              │    │
│  │  - Routes messages to/from PTY sessions                       │    │
│  │  - Handles session multiplexing                               │    │
│  └────────────────────┬──────────────────────────────────────────┘    │
│                       │                                                │
│  ┌────────────────────▼──────────────────────────────────────────┐    │
│  │                  PTY Manager                                   │    │
│  │  - Creates and manages PTY sessions                           │    │
│  │  - Terminal emulation and control                             │    │
│  │  - Session state persistence                                  │    │
│  │  - Output type detection (stdout/stderr/prompt)               │    │
│  └────────────────────┬──────────────────────────────────────────┘    │
│                       │                                                │
│           ┌───────────▼───────────┐                                   │
│           │      PTY Session      │                                   │
│           │   (Master/Slave FD)   │                                   │
│           └───────────┬───────────┘                                   │
│                       │                                                │
│           ┌───────────▼───────────┐                                   │
│           │   Claude CLI Process  │                                   │
│           │   Running in PTY      │                                   │
│           └───────────────────────┘                                   │
│                                                                        │
│  ┌──────────────────────────────────────────────────────────────┐    │
│  │              Workspace Volume (/workspace)                    │    │
│  │  - Mounted from host filesystem                               │    │
│  │  - Shared between agent and user                              │    │
│  └──────────────────────────────────────────────────────────────┘    │
└───────────────────────────────────────────────────────────────────────┘
```

## How PTY Communication Works

### 1. PTY Creation and Management

When an agent container starts:

1. **PTY Session Creation**: The `PtyManager` creates a pseudo-terminal using `pty.openpty()`
2. **Process Forking**: The agent CLI (Claude/AMP) is forked as a child process attached to the PTY slave
3. **Terminal Configuration**: Terminal size, mode, and attributes are configured
4. **Non-blocking I/O**: Master FD is set to non-blocking mode for efficient polling

```python
# PTY creation flow
master_fd, slave_fd = pty.openpty()
pid = os.fork()
if pid == 0:  # Child process
    # Attach to slave PTY
    os.dup2(slave_fd, 0)  # stdin
    os.dup2(slave_fd, 1)  # stdout  
    os.dup2(slave_fd, 2)  # stderr
    # Execute agent CLI
    os.execvp("claude", ["claude", "--project", "/workspace"])
```

### 2. Real-time I/O Streaming

The WebSocket bridge provides real-time bidirectional communication:

**Output Flow (Agent → User):**
1. Agent CLI writes to PTY (stdout/stderr)
2. PTY Manager reads from master FD
3. Output type detection (prompt, control sequences, etc.)
4. WebSocket bridge encodes data as base64
5. Broadcasts to all connected clients
6. Backend proxies to web dashboard

**Input Flow (User → Agent):**
1. User types in web dashboard
2. Message sent via WebSocket to backend
3. Backend routes to agent container
4. WebSocket bridge receives input message
5. PTY Manager writes to master FD
6. Agent CLI receives input via stdin

### 3. Message Protocol

WebSocket messages use a structured JSON format:

```json
{
  "type": "pty_output",
  "session_id": "session-123",
  "payload": {
    "data": "SGVsbG8gV29ybGQh",  // base64 encoded
    "type": "stdout"
  },
  "sequence": 42,
  "timestamp": 1634567890.123
}
```

Message types include:
- `pty_output`: Terminal output from agent
- `pty_input`: User input to agent
- `pty_resize`: Terminal resize event
- `session_create/close/attach/detach`: Session management
- `agent_message`: Structured agent responses
- `user_message`: User questions/feedback

### 4. Session Persistence

PTY sessions can be persisted and restored:

1. **State Saving**: Session state (PID, terminal size, scrollback) saved to disk
2. **Session Detach**: Clients can detach without killing the PTY
3. **Session Reattach**: New connections can attach to existing sessions
4. **Scrollback Buffer**: Terminal history preserved for context

### 5. Terminal Emulation Features

The PTY manager provides full terminal emulation:

- **Terminal Resize**: Handles SIGWINCH and terminal size changes
- **Control Sequences**: Processes ANSI escape codes
- **Output Detection**: Distinguishes stdout, stderr, prompts
- **Raw Mode**: Supports interactive terminal applications
- **Signal Handling**: Proper signal propagation to child process

## Backend Communication

### Current Integration Points

1. **MCP Server Communication**: 
   - Agents still use Omnara SDK to send structured messages
   - WebSocket layer is additional for real-time PTY streaming
   - Dual communication channels for compatibility

2. **Database Persistence**:
   - PTY output can be saved to messages table
   - Session state stored for recovery
   - Audit trail of all interactions

3. **Authentication**:
   - WebSocket connections authenticated with JWT
   - Session-level access control
   - Multi-tenant isolation

### Future Enhancements

1. **Unified Protocol**: Merge MCP and WebSocket protocols
2. **Binary Optimization**: Use binary WebSocket frames for PTY data
3. **Compression**: Add compression for large outputs
4. **Multiplexing**: Multiple PTY sessions over single WebSocket

## Container Networking

```yaml
# Docker networking configuration
services:
  agent-claude:
    networks:
      - omnara-network
    ports:
      - "8765:8765"  # WebSocket PTY bridge
    environment:
      WEBSOCKET_HOST: "0.0.0.0"
      WEBSOCKET_PORT: "8765"
```

The agent containers communicate:
- **With Backend**: Via Docker network (omnara-network)
- **With MCP Server**: Via internal Docker DNS (http://mcp-server:8080)
- **With External**: Via Docker bridge network

## Security Considerations

1. **PTY Isolation**: Each session runs in separate PTY with process isolation
2. **Input Sanitization**: User input sanitized before PTY injection
3. **Output Filtering**: Sensitive data can be filtered from output
4. **Session Limits**: Maximum sessions per user/container
5. **Resource Limits**: CPU/memory limits on PTY processes

## Performance Optimizations

1. **Output Buffering**: Intelligent buffering to reduce message frequency
2. **Selective Streaming**: Only stream when clients connected
3. **Compression**: Optional compression for large outputs
4. **Connection Pooling**: Reuse WebSocket connections
5. **Async I/O**: Non-blocking async operations throughout

## Example Usage

### Starting an Agent with PTY

```python
# In the agent container
from utils.pty_manager import AsyncPtyManager
from utils.websocket_bridge import WebSocketPtyBridge

# Initialize managers
pty_manager = AsyncPtyManager()
ws_bridge = WebSocketPtyBridge(pty_manager)

# Create PTY session for Claude
session = pty_manager.create_session(
    session_id="claude-123",
    command="claude --project /workspace",
    env={"ANTHROPIC_API_KEY": api_key},
    cwd="/workspace"
)

# Start WebSocket server
await ws_bridge.start_server()
```

### Connecting from Backend

```javascript
// In the backend/frontend
const ws = new WebSocket('ws://agent-claude:8765');

// Create session
ws.send(JSON.stringify({
  type: 'session_create',
  session_id: 'claude-123',
  payload: {
    command: 'claude --project /workspace',
    rows: 24,
    cols: 80
  }
}));

// Send user input
ws.send(JSON.stringify({
  type: 'pty_input',
  session_id: 'claude-123',
  payload: {
    data: btoa('Hello Claude\n')
  }
}));

// Receive output
ws.onmessage = (event) => {
  const msg = JSON.parse(event.data);
  if (msg.type === 'pty_output') {
    const output = atob(msg.payload.data);
    console.log('Agent output:', output);
  }
};
```

## Advantages of This Architecture

1. **Real-time Communication**: No polling delays, instant I/O streaming
2. **Full Terminal Support**: Complete terminal emulation, not just text
3. **Session Persistence**: Survive disconnections and container restarts
4. **Multi-client Support**: Multiple users can view same session
5. **Resource Efficiency**: Containers only run when needed
6. **Better Debugging**: Full terminal output visible for troubleshooting
7. **Interactive Features**: Supports interactive CLI features of agents

## Comparison with Host-based Agents

| Feature | Host-based | Containerized |
|---------|------------|---------------|
| Isolation | Process-level | Container-level |
| PTY Management | Direct | Wrapped + Streamed |
| Communication | File-based + HTTP | WebSocket + HTTP |
| Scalability | Limited | Horizontal scaling |
| Resource Control | OS-level | Container limits |
| Session Persistence | Complex | Built-in |
| Multi-tenant | Difficult | Native |
| Deployment | Manual | Automated |

This architecture provides a robust, scalable, and real-time solution for running AI agents in containers while maintaining full terminal capabilities and user interactivity.