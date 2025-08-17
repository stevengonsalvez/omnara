#!/bin/bash
# ABOUTME: Management script for Omnara agent containers
# Provides commands to start, stop, restart, and monitor agent containers

set -e

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Configuration
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$SCRIPT_DIR")"
COMPOSE_FILES="-f docker-compose.yml -f docker-compose.agents.yml"

# Default values
COMMAND=""
AGENT_TYPE=""
WORKSPACE_PATH=""
API_KEY=""
INSTANCE_ID=""
DETACHED=true

# Function to check if Docker is running
check_docker() {
    if ! docker info &> /dev/null; then
        echo -e "${RED}Docker is not running. Please start Docker first.${NC}"
        exit 1
    fi
}

# Function to check agent status
check_agent_status() {
    local agent=$1
    local container_name="omnara-agent-$agent"
    
    if docker ps --format "table {{.Names}}\t{{.Status}}\t{{.Ports}}" | grep -q "$container_name"; then
        local status=$(docker ps --format "{{.Status}}" -f name="$container_name")
        echo -e "${GREEN}✓ $agent agent is running${NC}"
        echo "  Status: $status"
        
        # Check health status
        local health=$(docker inspect --format='{{.State.Health.Status}}' "$container_name" 2>/dev/null || echo "no health check")
        if [ "$health" != "no health check" ]; then
            echo "  Health: $health"
        fi
    else
        echo -e "${YELLOW}○ $agent agent is not running${NC}"
    fi
}

# Function to start an agent
start_agent() {
    local agent=$1
    
    echo -e "${YELLOW}Starting $agent agent...${NC}"
    
    # Prepare environment variables
    local env_vars=""
    
    if [ -n "$WORKSPACE_PATH" ]; then
        env_vars="$env_vars WORKSPACE_PATH=$WORKSPACE_PATH"
    fi
    
    if [ -n "$API_KEY" ]; then
        case $agent in
            claude)
                env_vars="$env_vars CLAUDE_AGENT_API_KEY=$API_KEY"
                [ -n "$INSTANCE_ID" ] && env_vars="$env_vars CLAUDE_AGENT_INSTANCE_ID=$INSTANCE_ID"
                ;;
            amp)
                env_vars="$env_vars AMP_AGENT_API_KEY=$API_KEY"
                [ -n "$INSTANCE_ID" ] && env_vars="$env_vars AMP_AGENT_INSTANCE_ID=$INSTANCE_ID"
                ;;
            custom)
                env_vars="$env_vars CUSTOM_AGENT_API_KEY=$API_KEY"
                [ -n "$INSTANCE_ID" ] && env_vars="$env_vars CUSTOM_AGENT_INSTANCE_ID=$INSTANCE_ID"
                ;;
        esac
    fi
    
    # Start the agent
    local detach_flag=""
    if [ "$DETACHED" = true ]; then
        detach_flag="-d"
    fi
    
    cd "$PROJECT_ROOT"
    eval "$env_vars docker-compose $COMPOSE_FILES --profile agents --profile $agent up $detach_flag agent-$agent"
    
    if [ $? -eq 0 ]; then
        echo -e "${GREEN}✓ $agent agent started successfully${NC}"
        
        if [ "$DETACHED" = true ]; then
            echo ""
            echo "To view logs:"
            echo "  docker logs -f omnara-agent-$agent"
            echo ""
            echo "To stop:"
            echo "  $0 stop $agent"
        fi
    else
        echo -e "${RED}✗ Failed to start $agent agent${NC}"
        exit 1
    fi
}

# Function to stop an agent
stop_agent() {
    local agent=$1
    
    echo -e "${YELLOW}Stopping $agent agent...${NC}"
    
    cd "$PROJECT_ROOT"
    docker-compose $COMPOSE_FILES stop "agent-$agent"
    
    if [ $? -eq 0 ]; then
        echo -e "${GREEN}✓ $agent agent stopped${NC}"
    else
        echo -e "${RED}✗ Failed to stop $agent agent${NC}"
        exit 1
    fi
}

# Function to restart an agent
restart_agent() {
    local agent=$1
    stop_agent "$agent"
    sleep 2
    start_agent "$agent"
}

# Function to show agent logs
show_logs() {
    local agent=$1
    local container_name="omnara-agent-$agent"
    
    echo -e "${BLUE}Showing logs for $agent agent...${NC}"
    docker logs -f "$container_name"
}

# Function to execute command in agent container
exec_in_agent() {
    local agent=$1
    shift
    local command="$@"
    local container_name="omnara-agent-$agent"
    
    echo -e "${BLUE}Executing in $agent agent: $command${NC}"
    docker exec -it "$container_name" $command
}

# Function to show all agent statuses
show_all_status() {
    echo -e "${BLUE}Omnara Agent Status${NC}"
    echo "===================="
    echo ""
    
    for agent in claude amp custom; do
        check_agent_status "$agent"
        echo ""
    done
    
    # Show orchestrator status if running
    if docker ps --format "{{.Names}}" | grep -q "omnara-agent-orchestrator"; then
        echo -e "${GREEN}✓ Orchestrator is running${NC}"
        local status=$(docker ps --format "{{.Status}}" -f name="omnara-agent-orchestrator")
        echo "  Status: $status"
    fi
}

# Function to clean up agent volumes
cleanup_volumes() {
    echo -e "${YELLOW}Cleaning up agent volumes...${NC}"
    echo "This will remove all agent configuration and logs!"
    read -p "Are you sure? (y/N) " -n 1 -r
    echo
    
    if [[ $REPLY =~ ^[Yy]$ ]]; then
        docker volume rm omnara-claude-config omnara-claude-logs \
                        omnara-amp-config omnara-amp-cache omnara-amp-logs \
                        omnara-custom-config omnara-custom-logs \
                        2>/dev/null || true
        echo -e "${GREEN}✓ Volumes cleaned${NC}"
    else
        echo "Cancelled"
    fi
}

# Parse arguments
while [[ $# -gt 0 ]]; do
    case $1 in
        start|stop|restart|status|logs|exec|clean)
            COMMAND=$1
            shift
            if [ "$COMMAND" != "status" ] && [ "$COMMAND" != "clean" ]; then
                AGENT_TYPE=$1
                shift
            fi
            ;;
        --workspace|-w)
            WORKSPACE_PATH="$2"
            shift 2
            ;;
        --api-key|-k)
            API_KEY="$2"
            shift 2
            ;;
        --instance-id|-i)
            INSTANCE_ID="$2"
            shift 2
            ;;
        --foreground|-f)
            DETACHED=false
            shift
            ;;
        --help|-h)
            echo "Usage: $0 COMMAND [AGENT] [OPTIONS]"
            echo ""
            echo "Commands:"
            echo "  start AGENT     Start an agent container"
            echo "  stop AGENT      Stop an agent container"
            echo "  restart AGENT   Restart an agent container"
            echo "  status          Show status of all agents"
            echo "  logs AGENT      Show logs for an agent"
            echo "  exec AGENT CMD  Execute command in agent container"
            echo "  clean           Clean up agent volumes"
            echo ""
            echo "Agents:"
            echo "  claude          Claude AI agent"
            echo "  amp             AMP AI agent"
            echo "  custom          Custom agent template"
            echo ""
            echo "Options:"
            echo "  -w, --workspace PATH    Set workspace path"
            echo "  -k, --api-key KEY       Set API key for agent"
            echo "  -i, --instance-id ID    Set agent instance ID"
            echo "  -f, --foreground        Run in foreground (don't detach)"
            echo "  -h, --help              Show this help message"
            echo ""
            echo "Examples:"
            echo "  $0 start claude -w /path/to/project -k YOUR_API_KEY"
            echo "  $0 status"
            echo "  $0 logs amp"
            echo "  $0 exec claude python --version"
            exit 0
            ;;
        *)
            if [ "$COMMAND" = "exec" ] && [ -n "$AGENT_TYPE" ]; then
                # Remaining args are the command to execute
                break
            else
                echo -e "${RED}Unknown option: $1${NC}"
                echo "Use --help for usage information"
                exit 1
            fi
            ;;
    esac
done

# Check Docker
check_docker

# Execute command
case $COMMAND in
    start)
        if [ -z "$AGENT_TYPE" ]; then
            echo -e "${RED}Please specify an agent type (claude, amp, custom)${NC}"
            exit 1
        fi
        start_agent "$AGENT_TYPE"
        ;;
    stop)
        if [ -z "$AGENT_TYPE" ]; then
            echo -e "${RED}Please specify an agent type (claude, amp, custom)${NC}"
            exit 1
        fi
        stop_agent "$AGENT_TYPE"
        ;;
    restart)
        if [ -z "$AGENT_TYPE" ]; then
            echo -e "${RED}Please specify an agent type (claude, amp, custom)${NC}"
            exit 1
        fi
        restart_agent "$AGENT_TYPE"
        ;;
    status)
        show_all_status
        ;;
    logs)
        if [ -z "$AGENT_TYPE" ]; then
            echo -e "${RED}Please specify an agent type (claude, amp, custom)${NC}"
            exit 1
        fi
        show_logs "$AGENT_TYPE"
        ;;
    exec)
        if [ -z "$AGENT_TYPE" ]; then
            echo -e "${RED}Please specify an agent type (claude, amp, custom)${NC}"
            exit 1
        fi
        exec_in_agent "$AGENT_TYPE" "$@"
        ;;
    clean)
        cleanup_volumes
        ;;
    *)
        echo -e "${RED}Please specify a command${NC}"
        echo "Use --help for usage information"
        exit 1
        ;;
esac