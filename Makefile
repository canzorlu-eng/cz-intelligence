.PHONY: init up down logs ps test e2e secrets reset password
init: ; @test ! -e .env || { echo ".env already exists"; exit 1; }
	@umask 077; sed -E -e "s/^ADMIN_PASSWORD=/&$$(openssl rand -hex 10)/" -e "s/^SESSION_SECRET=/&$$(openssl rand -hex 32)/" \
		-e "s/^POSTGRES_PASSWORD=/&$$(openssl rand -hex 16)/" -e "s/^SEARXNG_SECRET=/&$$(openssl rand -hex 32)/" .env.example > .env
	@echo "Created .env. Add your OPENAI_API_KEY to it, then run: make up"
up: .env ; docker compose up -d --build --wait && echo "Ready: http://127.0.0.1:8088"
down: ; docker compose --profile test down --remove-orphans
logs: ; docker compose logs -f app
ps: ; docker compose ps
test: .env ; docker compose --profile test run --rm --build test
e2e: up ; docker compose --profile test run --rm e2e
secrets: ; docker run --rm -v "$(CURDIR):/repo:ro" zricethezav/gitleaks:latest dir /repo --config /repo/.gitleaks.toml --redact --no-banner
password: ; @grep ^ADMIN_PASSWORD .env | cut -d= -f2
reset: ; @read -p "This deletes ALL data. Type 'delete' to continue: " a && [ "$$a" = delete ] && docker compose --profile test down -v --remove-orphans
.env: ; @echo "No .env yet. Run: make init"; exit 1
