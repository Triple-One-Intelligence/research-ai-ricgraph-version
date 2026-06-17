# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

.PHONY: all dev up down nuke labelSELinux watch wapi wui \
        deploy undeploy ci-deploy \
        logs logs-api logs-ui logs-ric \
        enrich enrich-force enrich-departments enrich-departments-force \
        enrich-affiliations enrich-affiliations-force harvest \
        neo4j-backup neo4j-restore \
        tunnel \
        lint format test test-unit test-integration test-smoke test-image \
        benchmark-chat-context

NEO4J_BACKUP_DIR := /var/backups/research-ai



all:
	@printf "Usage: make <target>\n\
\n\
dev\n\
  up            build and start the dev pod\n\
  down          stop the dev pod\n\
  tunnel        open SSH tunnel to the server (blocking)\n\
  dev           up + tunnel\n\
  watch         tail all dev pod logs\n\
  wapi          tail api logs\n\
  wui           tail frontend logs\n\
  labelSELinux  relabel files for SELinux container access\n\
\n\
data\n\
  enrich                    run enrichment script (abstracts + embeddings)\n\
  enrich-force              run enrichment script (force re-enrich)\n\
  enrich-departments        enrich persons with Pure department data\n\
  enrich-departments-force  re-enrich all persons with Pure department data\n\
  enrich-affiliations       enrich non-UU persons with OpenAlex affiliation data\n\
  enrich-affiliations-force re-enrich all non-UU persons with OpenAlex affiliation data\n\
  harvest       run ricgraph harvest\n\
  neo4j-backup  backup neo4j data to $(NEO4J_BACKUP_DIR)\n\
  neo4j-restore restore neo4j data from $(NEO4J_BACKUP_DIR)\n\
\n\
prod\n\
  deploy        full production deploy (build, install, start, pull models)\n\
  ci-deploy     partial deploy for CI (api + frontend only)\n\
  undeploy      stop and remove all production services\n\
  logs          tail api + frontend + ricgraph logs\n\
  logs-api      tail api logs\n\
  logs-ui       tail frontend logs\n\
  logs-ric      tail ricgraph logs\n\
\n\
test\n\
  lint          ruff lint check\n\
  format        ruff format (rewrites files)\n\
  test          run all tests\n\
  test-unit     unit tests only (no services needed)\n\
  test-integration  integration tests (requires: make dev)\n\
  test-smoke    smoke tests against server deployment\n\
  test-image    build test container images\n\
\n\
misc\n\
  nuke          wipe all containers, pods, volumes, and images\n"


# --- dev ---

up:
	podman build -t research-ai-api:dev -f ./api/Containerfile .
	mkdir -p .caddy/data .caddy/config
	set -a; . ./kube/research-ai-dev.env; set +a; \
	envsubst < kube/pod-dev.yaml | podman kube play -

down:
	set -a; . ./kube/research-ai-dev.env; set +a; \
	envsubst < kube/pod-dev.yaml | podman kube down - 2>/dev/null || true

tunnel:
	@. ./kube/research-ai-dev.env; \
	echo "Opened SSH tunnel to $$REMOTE_SERVER"; \
	ssh -N \
	    -L 7474:localhost:7474 \
	    -L 7687:localhost:7687 \
	    -L 11434:localhost:11434 \
	    -L 18080:localhost:3030 \
	    $$REMOTE_SERVER

dev: up tunnel

labelSELinux:
	sudo chcon -R -t container_file_t -l s0 frontend api .
	sudo chcon -t container_file_t -l s0 caddy/Caddyfile.dev

watch:
	podman pod logs -f research-ai

wapi:
	podman logs -f research-ai-api

wui:
	podman logs -f research-ai-frontend


# --- data ---

enrich:
	podman exec research-ai-api python -m scripts.enrich

enrich-force:
	podman exec research-ai-api python -m scripts.enrich --force

enrich-departments:
	set -a; . ./kube/research-ai-dev.env; set +a; \
	podman exec -e PURE_URL=$$PURE_URL -e PURE_API_KEY=$$PURE_API_KEY research-ai-api python -m scripts.enrich_departments

enrich-departments-force:
	set -a; . ./kube/research-ai-dev.env; set +a; \
	podman exec -e PURE_URL=$$PURE_URL -e PURE_API_KEY=$$PURE_API_KEY research-ai-api python -m scripts.enrich_departments --force

enrich-affiliations:
	podman exec research-ai-api python -m scripts.enrich_affiliations

enrich-affiliations-force:
	podman exec research-ai-api python -m scripts.enrich_affiliations --force

harvest:
	podman exec research-ai-ricgraph make run_bash_script

neo4j-backup:
	mkdir -p $(NEO4J_BACKUP_DIR)
	systemctl stop research-ai-neo4j.service
	podman run --rm --entrypoint "" \
	    -v neo4j-data:/data:ro \
	    -v $(NEO4J_BACKUP_DIR):/backup \
	    docker.io/library/neo4j:5 \
	    bash -c "cp -a /data/. /backup/neo4j-data/"
	systemctl start research-ai-neo4j.service

neo4j-restore:
	@if [ ! -d $(NEO4J_BACKUP_DIR)/neo4j-data ]; then \
	    echo "No backup found at $(NEO4J_BACKUP_DIR)/neo4j-data/"; exit 1; \
	fi
	systemctl stop research-ai-neo4j.service
	podman run --rm --entrypoint "" \
	    -v neo4j-data:/data \
	    -v $(NEO4J_BACKUP_DIR):/backup:ro \
	    docker.io/library/neo4j:5 \
	    bash -c "rm -rf /data/* && cp -a /backup/neo4j-data/. /data/"
	systemctl start research-ai-neo4j.service


# --- prod ---

deploy:
	podman build -t research-ai-api:prod -f ./api/Containerfile .
	set -a; . ./kube/research-ai-prod.env; set +a; \
	podman build -t research-ai-frontend:prod -f ./frontend/Containerfile .

	mkdir -p /etc/containers/systemd /etc/research-ai
	install -m 0644 kube/research-ai-net.network         /etc/containers/systemd/
	install -m 0644 kube/research-ai-frontend.container  /etc/containers/systemd/
	install -m 0644 kube/research-ai-api.container       /etc/containers/systemd/
	install -m 0644 kube/research-ai-ricgraph.container  /etc/containers/systemd/
	install -m 0644 kube/research-ai-neo4j.container     /etc/containers/systemd/
	install -m 0644 kube/research-ai-ai.container        /etc/containers/systemd/
	install -m 0644 kube/research-ai-prod.env            /etc/research-ai/
	set -a; . ./kube/research-ai-prod.env; set +a; \
	envsubst < kube/ricgraph.ini > /etc/research-ai/ricgraph.ini && chmod 0640 /etc/research-ai/ricgraph.ini

	podman network create research-ai-net --subnet=10.89.0.0/24 --gateway=10.89.0.1 2>/dev/null || true
	podman volume create caddy-data   2>/dev/null || true
	podman volume create caddy-config 2>/dev/null || true
	podman volume create neo4j-data   2>/dev/null || true
	podman volume create ai-data      2>/dev/null || true

	systemctl daemon-reload
	systemctl restart --now research-ai-neo4j.service
	systemctl restart --now research-ai-ai.service
	systemctl restart --now research-ai-ricgraph.service
	systemctl restart --now research-ai-api.service
	systemctl restart --now research-ai-frontend.service

	# Wait for Ollama to come up, then pull the embed and chat models listed in the env file
	@set -a; . ./kube/research-ai-prod.env; set +a; \
	for i in 1 2 3 4 5; do curl -sf http://127.0.0.1:11434/api/tags >/dev/null && break || sleep 5; done; \
	for model in $$EMBED_MODEL $$CHAT_MODEL; do \
	    echo "  pulling $$model..."; \
	    curl -sf http://127.0.0.1:11434/api/pull -d "{\"name\":\"$$model\"}" | tail -1; \
	done

ci-deploy:
	podman build -t research-ai-api:prod -f ./api/Containerfile .
	set -a; . ./kube/research-ai-prod.env; set +a; \
	podman build -t research-ai-frontend:prod -f ./frontend/Containerfile .
	sudo install -m 0644 kube/research-ai-frontend.container /etc/containers/systemd/
	sudo install -m 0644 kube/research-ai-api.container      /etc/containers/systemd/
	sudo systemctl daemon-reload
	sudo systemctl restart research-ai-api.service
	sudo systemctl restart research-ai-frontend.service

undeploy:
	-systemctl stop research-ai-frontend.service 2>/dev/null || true
	-systemctl stop research-ai-api.service 2>/dev/null || true
	-systemctl stop research-ai-ricgraph.service 2>/dev/null || true
	-systemctl stop research-ai-neo4j.service 2>/dev/null || true
	-systemctl stop research-ai-ai.service 2>/dev/null || true
	-systemctl stop research-ai-net-network.service 2>/dev/null || true
	rm -f /etc/research-ai/research-ai-prod.env
	rm -f /etc/containers/systemd/research-ai-net.network
	rm -f /etc/containers/systemd/research-ai-frontend.container
	rm -f /etc/containers/systemd/research-ai-api.container
	rm -f /etc/containers/systemd/research-ai-ricgraph.container
	rm -f /etc/containers/systemd/research-ai-neo4j.container
	rm -f /etc/containers/systemd/research-ai-ai.container
	systemctl daemon-reload

logs:
	journalctl -f \
	    -u research-ai-api.service \
	    -u research-ai-frontend.service \
	    -u research-ai-ricgraph.service

logs-api:
	journalctl -u research-ai-api.service -f

logs-ui:
	journalctl -u research-ai-frontend.service -f

logs-ric:
	journalctl -u research-ai-ricgraph.service -f


# --- test ---

test-image:
	podman build -t research-ai-api:dev -f ./api/Containerfile . -q
	podman build -t research-ai-test:dev -f ./api/Containerfile.test . -q

lint: test-image
	podman run --rm -t -v ./api:/work:ro research-ai-test:dev \
	    ruff check --no-cache app tests

format: test-image
	podman run --rm -t -v ./api:/work research-ai-test:dev \
	    sh -c "ruff check --fix app tests; ruff format app tests"

test-unit: test-image
	podman run --rm -t --network host -v ./api:/work:ro research-ai-test:dev \
	    python -m pytest tests/unit/ -v --tb=short

test-integration: test-image
	podman run --rm -t --network host -v ./api:/work:ro research-ai-test:dev \
	    python -m pytest tests/integration/ -v --tb=long

test-smoke: test-image
	podman run --rm -t --network host -v ./api:/work:ro research-ai-test:dev \
	    python -m pytest tests/system/test_smoke.py -v --tb=short


test: lint test-unit test-integration test-smoke


# Benchmark Ollama chat latency/VRAM at 8K/16K/32K context (run on prod A10 host).
benchmark-chat-context: test-image
	podman run --rm -t --network host \
	    -e AI_SERVICE_URL=$${AI_SERVICE_URL:-http://host.containers.internal:11434} \
	    -e CHAT_MODEL=$${CHAT_MODEL:-command-r:7b} \
	    -v ./api:/work:ro research-ai-test:dev \
	    python -m scripts.benchmark_chat_context


# --- misc ---

nuke:
	-podman ps -aq | xargs -r podman rm -f
	-podman pod ps -q | xargs -r podman pod rm -f
	-podman volume ls -q | xargs -r podman volume rm -f
	-podman images -aq | xargs -r podman rmi -f
	podman system prune -a -f --volumes
