#!/bin/bash
# ABOUTME: Build script for Omnara agent containers
# Builds base image and specific agent images with proper tagging

set -e

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Configuration
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$SCRIPT_DIR")"
AGENTS_DIR="$PROJECT_ROOT/agents"

# Default values
BUILD_BASE=true
BUILD_CLAUDE=false
BUILD_AMP=false
BUILD_CUSTOM=false
BUILD_ALL=false
TAG="latest"
REGISTRY=""
PUSH=false

# Parse arguments
while [[ $# -gt 0 ]]; do
    case $1 in
        --base)
            BUILD_BASE=true
            shift
            ;;
        --claude)
            BUILD_CLAUDE=true
            shift
            ;;
        --amp)
            BUILD_AMP=true
            shift
            ;;
        --custom)
            BUILD_CUSTOM=true
            shift
            ;;
        --all)
            BUILD_ALL=true
            shift
            ;;
        --tag)
            TAG="$2"
            shift 2
            ;;
        --registry)
            REGISTRY="$2"
            shift 2
            ;;
        --push)
            PUSH=true
            shift
            ;;
        --help)
            echo "Usage: $0 [options]"
            echo ""
            echo "Options:"
            echo "  --base        Build base agent image (default: true)"
            echo "  --claude      Build Claude agent image"
            echo "  --amp         Build AMP agent image"
            echo "  --custom      Build custom agent template"
            echo "  --all         Build all agent images"
            echo "  --tag TAG     Docker image tag (default: latest)"
            echo "  --registry R  Docker registry to use"
            echo "  --push        Push images to registry after building"
            echo "  --help        Show this help message"
            exit 0
            ;;
        *)
            echo -e "${RED}Unknown option: $1${NC}"
            exit 1
            ;;
    esac
done

# If --all is specified, build everything
if [ "$BUILD_ALL" = true ]; then
    BUILD_BASE=true
    BUILD_CLAUDE=true
    BUILD_AMP=true
    BUILD_CUSTOM=true
fi

# Function to build Docker image
build_image() {
    local name=$1
    local dockerfile=$2
    local context=$3
    local base_image=$4
    
    echo -e "${YELLOW}Building $name image...${NC}"
    
    # Construct image name
    if [ -n "$REGISTRY" ]; then
        image_name="$REGISTRY/omnara-agent-$name:$TAG"
    else
        image_name="omnara-agent-$name:$TAG"
    fi
    
    # Build arguments
    build_args=""
    if [ -n "$base_image" ]; then
        build_args="--build-arg BASE_IMAGE=$base_image"
    fi
    
    # Build the image
    docker build \
        -f "$dockerfile" \
        -t "$image_name" \
        $build_args \
        "$context"
    
    if [ $? -eq 0 ]; then
        echo -e "${GREEN}✓ Successfully built $image_name${NC}"
        
        # Push if requested
        if [ "$PUSH" = true ] && [ -n "$REGISTRY" ]; then
            echo -e "${YELLOW}Pushing $image_name to registry...${NC}"
            docker push "$image_name"
            if [ $? -eq 0 ]; then
                echo -e "${GREEN}✓ Successfully pushed $image_name${NC}"
            else
                echo -e "${RED}✗ Failed to push $image_name${NC}"
                exit 1
            fi
        fi
    else
        echo -e "${RED}✗ Failed to build $name image${NC}"
        exit 1
    fi
    
    echo ""
}

# Check Docker is available
if ! command -v docker &> /dev/null; then
    echo -e "${RED}Docker is not installed or not in PATH${NC}"
    exit 1
fi

echo -e "${GREEN}Starting Omnara Agent Container Build${NC}"
echo "========================================="
echo "Project root: $PROJECT_ROOT"
echo "Tag: $TAG"
if [ -n "$REGISTRY" ]; then
    echo "Registry: $REGISTRY"
fi
echo ""

# Build base image
if [ "$BUILD_BASE" = true ]; then
    # First, ensure Omnara SDK is available
    if [ ! -d "$PROJECT_ROOT/omnara" ]; then
        echo -e "${RED}Omnara SDK not found at $PROJECT_ROOT/omnara${NC}"
        echo "Please ensure the Omnara SDK is in the correct location"
        exit 1
    fi
    
    build_image "base" \
        "$AGENTS_DIR/base/Dockerfile" \
        "$PROJECT_ROOT" \
        ""
fi

# Get base image name for dependent builds
if [ -n "$REGISTRY" ]; then
    BASE_IMAGE="$REGISTRY/omnara-agent-base:$TAG"
else
    BASE_IMAGE="omnara-agent-base:$TAG"
fi

# Build Claude agent
if [ "$BUILD_CLAUDE" = true ]; then
    # Copy integration files to build context
    cp -f "$PROJECT_ROOT/integrations/cli_wrappers/claude_code/claude_wrapper_v3.py" \
        "$AGENTS_DIR/claude/claude_wrapper.py" 2>/dev/null || true
    cp -f "$PROJECT_ROOT/integrations/cli_wrappers/claude_code/session_reset_handler.py" \
        "$AGENTS_DIR/claude/session_handler.py" 2>/dev/null || true
    
    build_image "claude" \
        "$AGENTS_DIR/claude/Dockerfile" \
        "$PROJECT_ROOT" \
        "$BASE_IMAGE"
fi

# Build AMP agent
if [ "$BUILD_AMP" = true ]; then
    # Copy integration files to build context
    cp -f "$PROJECT_ROOT/integrations/cli_wrappers/amp/amp.py" \
        "$AGENTS_DIR/amp/amp_wrapper.py" 2>/dev/null || true
    
    build_image "amp" \
        "$AGENTS_DIR/amp/Dockerfile" \
        "$PROJECT_ROOT" \
        "$BASE_IMAGE"
fi

# Build custom template
if [ "$BUILD_CUSTOM" = true ]; then
    # Create custom template Dockerfile if it doesn't exist
    if [ ! -f "$AGENTS_DIR/custom-template/Dockerfile" ]; then
        echo -e "${YELLOW}Creating custom agent template...${NC}"
        mkdir -p "$AGENTS_DIR/custom-template"
        cat > "$AGENTS_DIR/custom-template/Dockerfile" << 'EOF'
# Custom Agent Template
FROM omnara-agent-base:latest

USER agent
WORKDIR /home/agent

# Add your custom agent code here
# COPY --chown=agent:agent your_wrapper.py /home/agent/

# Add custom requirements
# COPY --chown=agent:agent requirements-custom.txt /tmp/
# RUN pip install --no-cache-dir -r /tmp/requirements-custom.txt

# Set agent type
ENV OMNARA_AGENT_TYPE="custom"

# Custom startup command
CMD ["python", "-c", "print('Custom agent started. Override this command.')"]
EOF
    fi
    
    build_image "custom" \
        "$AGENTS_DIR/custom-template/Dockerfile" \
        "$PROJECT_ROOT" \
        "$BASE_IMAGE"
fi

echo -e "${GREEN}Build complete!${NC}"
echo ""
echo "To run an agent, use:"
echo "  docker-compose -f docker-compose.yml -f docker-compose.agents.yml up agent-claude"
echo ""
echo "Or run with custom workspace:"
echo "  WORKSPACE_PATH=/path/to/project docker-compose -f docker-compose.yml -f docker-compose.agents.yml up agent-amp"