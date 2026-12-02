.PHONY: up down build logs ps web mcp web-build mcp-build web-logs mcp-logs web-down mcp-down

# Start all services
up:
	docker compose up -d

# Start only the web service
web:
	docker compose up -d web

# Start only the mcp service
mcp:
	docker compose up -d mcp

# Build all images
build:
	docker compose build

# Build only the web image
web-build:
	docker compose build web

# Build only the mcp image
mcp-build:
	docker compose build mcp

# Stop all services
down:
	docker compose down

# Stop only the web service
web-down:
	docker compose stop web

# Stop only the mcp service
mcp-down:
	docker compose stop mcp

# Tail logs for all services
logs:
	docker compose logs -f

# Tail logs for the web service
web-logs:
	docker compose logs -f web

# Tail logs for the mcp service
mcp-logs:
	docker compose logs -f mcp

# Show running containers
ps:
	docker compose ps
