.PHONY: run-microservice clean-microservice


run-microservice:
	docker compose up -d --build

clean-microservice:
	docker compose down --volumes --rmi local