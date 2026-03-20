.PHONY: run-microservice clean-microservice run-eval


run-microservice:
	docker compose up -d --build

clean-microservice:
	docker compose down --volumes --rmi local

run-eval:
	uv run python -m eval.run_ragas_eval
