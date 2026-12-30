COMPOSE = docker compose -f local.yml

.PHONY: build phone down logs test lint migrations migrate db ledger payday practice holidays staff

# Start everything: http://localhost:3000, emails at http://localhost:8025
# The web container goes first, or it would keep its old packages
build:
	$(COMPOSE) rm --stop --force --volumes web
	$(COMPOSE) up --build -d --remove-orphans

# Try it on a phone on the same Wi-Fi. If it finds the wrong address: make phone ip=192.168.1.20
phone:
	./phone.sh $(ip)

down:
	$(COMPOSE) down

logs:
	$(COMPOSE) logs -f api celeryworker web

# Uses its own throwaway database. Needs: pip install -r backend/requirements-dev.txt
test:
	backend/tests/run.sh $(args)

lint:
	venv/bin/ruff check backend migrations
	cd web && npm run lint && npm run typecheck

# make migrations name="add payments"
migrations:
	$(COMPOSE) run --rm migrate alembic revision --autogenerate -m "$(name)"

migrate:
	$(COMPOSE) run --rm migrate

db:
	$(COMPOSE) exec postgres sh -c 'psql -U "$$POSTGRES_USER" -d "$$POSTGRES_DB"'

# Money held, owed and earned, and whether it balances
ledger:
	$(COMPOSE) exec api python -m backend.app.scripts.show_ledger

# For demos: send the next payouts at once, with today's money too
payday:
	$(COMPOSE) exec api python -m backend.app.scripts.pay_now

# For demos: a shop with simulated sales, a large payout and a business to check
practice:
	$(COMPOSE) exec api python -m backend.app.scripts.practice_shop

# Days without payouts. make holidays args="add 2027-03-10 Shaqq Day", or "remove 2027-03-10"
holidays:
	$(COMPOSE) exec api python -m backend.app.scripts.holidays $(args)

# make staff args="ama@example.com support Ama Mensah"
staff:
	$(COMPOSE) exec api python -m backend.app.scripts.add_staff $(args)

# When someone lost their phone and no admin can sign in. make reset-authenticator args="ama@example.com"
reset-authenticator:
	$(COMPOSE) exec api python -m backend.app.scripts.reset_authenticator $(args)
