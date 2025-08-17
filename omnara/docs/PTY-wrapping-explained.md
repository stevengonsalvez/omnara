# Understanding PTY Wrapping in Omnara: Host vs Container

## The Core Concept

**PTY (Pseudo-Terminal)** wrapping is how Omnara intercepts and monitors AI agent CLI interactions. The key insight is:

1. **The AI CLI tools (Claude, AMP) are REAL command-line programs** that expect to run in a terminal
2. **We wrap them in a PTY** to capture their input/output while preserving terminal behavior
3. **This wrapping happens THE SAME WAY** in both host and container environments

## How PTY Wrapping Works

### Non-Dockerized (Host) Version

When you run Omnara on your host machine:

```bash
# What the user types:
omnara-claude  # or python claude_wrapper.py

# What actually happens:
```

```python
# claude_wrapper.py does this:
def run_claude_with_pty(self):
    # 1. Find the actual Claude CLI binary
    claude_path = shutil.which("claude")  # e.g., /usr/local/bin/claude
    
    # 2. Create a pseudo-terminal
    child_pid, master_fd = pty.fork()
    
    if child_pid == 0:
        # Child process: Execute the REAL Claude CLI
        os.execvp(claude_path, ["claude", "--session-id", session_id])
    else:
        # Parent process: Handle I/O between PTY and Omnara
        while True:
            # Read from PTY (Claude's output)
            output = os.read(master_fd, 4096)
            # Send to Omnara backend
            omnara_client.send_message(output)
            
            # Read from Omnara (user input)
            user_input = omnara_client.get_pending_messages()
            # Write to PTY (Claude's input)
            os.write(master_fd, user_input)
```

**The flow:**
```
User Terminal → Python Wrapper → PTY → Real Claude CLI
                     ↓               ↑
                  Omnara API    (bidirectional)
```

### Dockerized (Container) Version

In the container, **IT'S EXACTLY THE SAME**:

```dockerfile
# In the Dockerfile, we install the REAL Claude CLI:
RUN npm install -g @anthropic-ai/claude-cli

# Then we run the SAME Python wrapper:
CMD ["python", "/home/agent/claude_wrapper.py"]
```

The Python wrapper in the container does **exactly the same thing**:

```python
# Inside the container, claude_wrapper.py still does:
def run_claude_with_pty(self):
    # 1. Find Claude CLI (now at /usr/local/bin/claude in container)
    claude_path = shutil.which("claude")
    
    # 2. Create PTY (same as host)
    child_pid, master_fd = pty.fork()
    
    if child_pid == 0:
        # Execute the REAL Claude CLI (inside container)
        os.execvp(claude_path, ["claude", "--session-id", session_id])
    else:
        # Handle I/O (now also to WebSocket)
        # ... same PTY handling code ...
```

**The flow in container:**
```
Container Shell → Python Wrapper → PTY → Real Claude CLI
                       ↓              ↑
                  WebSocket + API  (bidirectional)
```

## Why the Current Dockerfiles Don't Install Real CLIs

### The Problem: Claude CLI Isn't Publicly Available

1. **Claude CLI (`@anthropic-ai/claude-cli`) doesn't exist on npm** - It's not a public package
2. **The "claude" command users have** comes from:
   - Anthropic's VS Code extension (proprietary)
   - Claude Desktop app (proprietary)
   - Internal Anthropic tools (not public)

3. **AMP CLI** similarly isn't publicly distributed

### What We Did Instead (Placeholder)

In our Dockerfiles, we created **placeholders**:

```dockerfile
# Current Dockerfile (placeholder):
RUN echo '#!/bin/bash\necho "Claude CLI placeholder"' > /usr/local/bin/claude
```

This is why you need to:
1. **Either get the real CLI binary** and copy it into the container
2. **Or create a mock CLI** for testing

## How to Get the Real CLIs

### Option 1: Copy from Host

If you have Claude CLI on your host:

```bash
# Find your Claude CLI
which claude  # e.g., /Users/you/.npm-global/bin/claude

# Copy it to the build context
cp $(which claude) agents/claude/claude-cli

# Update Dockerfile
COPY --chown=agent:agent claude-cli /usr/local/bin/claude
RUN chmod +x /usr/local/bin/claude
```

### Option 2: Install from Private Registry

If your organization has a private npm registry:

```dockerfile
# Configure npm to use private registry
RUN npm config set registry https://your-registry.com
RUN npm config set //your-registry.com/:_authToken=${NPM_TOKEN}

# Install private package
RUN npm install -g @your-org/claude-cli
```

### Option 3: Use Mock for Testing

Create a mock that simulates Claude's behavior:

```bash
#!/usr/bin/env python3
# mock_claude.py - Simulates Claude CLI for testing

import sys
import time

print("Welcome to Mock Claude CLI")
print(f"Session ID: {sys.argv[2] if len(sys.argv) > 2 else 'default'}")

while True:
    try:
        user_input = input("\nYou: ")
        print("\nThinking...")
        time.sleep(1)
        print(f"\nClaude: I understand you said: '{user_input}'")
        print("I'm a mock Claude for testing PTY wrapping.")
        
        if user_input.lower() in ['exit', 'quit']:
            break
    except EOFError:
        break
```

## The Complete Picture

### Non-Dockerized Flow
```
1. User runs: omnara-claude
2. Python wrapper starts
3. Wrapper creates PTY
4. Wrapper forks and execs real Claude CLI in PTY
5. Wrapper monitors PTY I/O
6. Wrapper sends I/O to Omnara API
7. Omnara backend stores messages in DB
8. Web dashboard shows agent output
```

### Dockerized Flow
```
1. Container starts with Python wrapper as entrypoint
2. Wrapper creates PTY (inside container)
3. Wrapper forks and execs real Claude CLI in PTY (inside container)
4. Wrapper monitors PTY I/O
5. Wrapper sends I/O via WebSocket to backend
6. Backend stores messages in DB
7. Web dashboard connects via WebSocket for real-time view
```

## Key Insights

1. **PTY wrapping happens at the Python level**, not at the Docker level
2. **The container doesn't wrap the PTY** - the Python script inside does
3. **The same Python wrapper works** in both host and container
4. **The real CLI must be installed** in both environments
5. **WebSocket addition** in containers is for better real-time streaming

## Testing Without Real CLIs

To test the PTY wrapping without real CLIs:

```bash
# Test with bash as a mock CLI
docker run -it omnara-agent-base python -c "
import pty, os
# Create PTY and run bash instead of Claude
child_pid, master_fd = pty.fork()
if child_pid == 0:
    os.execvp('/bin/bash', ['/bin/bash'])
else:
    # This is where we'd handle I/O
    import select, sys
    while True:
        r, w, e = select.select([master_fd, sys.stdin], [], [])
        if master_fd in r:
            output = os.read(master_fd, 1024)
            sys.stdout.write(output.decode())
            sys.stdout.flush()
        if sys.stdin in r:
            input_data = os.read(sys.stdin.fileno(), 1024)
            os.write(master_fd, input_data)
"
```

This demonstrates that PTY wrapping works the same way whether you're wrapping bash, Claude, or any other CLI tool.

## Summary

- **PTY wrapping is a Python technique**, not a Docker feature
- **The same code works** in host and container
- **You need the real CLI binaries** for production use
- **Containers add isolation and WebSocket streaming** but don't change PTY mechanics
- **The "dockerized PTY wrap"** means running the PTY wrapper inside Docker, not Docker doing the PTY wrapping