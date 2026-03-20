import argparse
from copy import deepcopy
import json
import math
from pathlib import Path
from statistics import mean

from datasets import Dataset
from ragas import evaluate
from ragas.metrics import answer_relevancy, faithfulness
from langchain_openai import ChatOpenAI

from internal.config.secret import SecretManager
from internal.core.factory import embeddings, service, weaviate_client


def load_questions(path: Path) -> list[dict]:
    with path.open() as file:
        payload = json.load(file)

    if not isinstance(payload, list):
        raise ValueError("Question file must contain a JSON list.")

    questions = []
    for item in payload:
        if not isinstance(item, dict):
            raise ValueError("Each item must be a JSON object.")
        if not isinstance(item.get("question"), str):
            raise ValueError("Each item must include a string 'question' field.")
        if not isinstance(item.get("expected_answer"), str):
            raise ValueError("Each item must include a string 'expected_answer' field.")
        if not isinstance(item.get("expected_citation"), str):
            raise ValueError("Each item must include a string 'expected_citation' field.")
        questions.append(item)

    return questions


def build_dataset(items: list[dict]) -> Dataset:
    rows = []

    for index, item in enumerate(items, start=1):
        question = item["question"]
        print(f"[{index}/{len(items)}] Generating answer for evaluation")
        service.reset_history()
        response = service.ask_agent(question)
        contexts = service.retrieve_contexts(question)

        rows.append(
            {
                "user_input": question,
                "response": response.message,
                "retrieved_contexts": contexts,
                "reference": item["expected_answer"],
                "reference_contexts": [item["expected_citation"]],
                "expected_answer": item["expected_answer"],
                "expected_citation": item["expected_citation"],
                "actual_citation_page": response.citation_source_page,
                "actual_citation_chunk": response.citation_chunk,
            }
        )

    return Dataset.from_list(rows)


def main():
    parser = argparse.ArgumentParser(
        description="Evaluate faithfulness and answer relevancy with Ragas."
    )
    parser.add_argument(
        "--questions",
        default="eval/questions.json",
        help="Path to a JSON file containing a list of question objects.",
    )
    parser.add_argument(
        "--output",
        default="eval/ragas_report.json",
        help="Where to write the evaluation report JSON.",
    )
    parser.add_argument(
        "--judge-model",
        default="gpt-4o-mini",
        help="OpenAI model to use as the Ragas judge.",
    )
    args = parser.parse_args()

    question_path = Path(args.questions)
    output_path = Path(args.output)

    try:
        judge_llm = ChatOpenAI(
            model=args.judge_model,
            api_key=SecretManager.OPENAI_KEY,
            temperature=0,
            max_completion_tokens=1200,
        )
        faithfulness_metric = deepcopy(faithfulness)
        faithfulness_metric.llm = judge_llm

        answer_relevancy_metric = deepcopy(answer_relevancy)
        answer_relevancy_metric.llm = judge_llm
        answer_relevancy_metric.embeddings = embeddings

        metrics = [faithfulness_metric, answer_relevancy_metric]

        questions = load_questions(question_path)
        dataset = build_dataset(questions)

        result = evaluate(
            dataset=dataset,
            metrics=metrics,
            llm=judge_llm,
            embeddings=embeddings,
            show_progress=True,
            raise_exceptions=False,
        )

        rows = result.to_pandas().to_dict(orient="records")
        valid_faithfulness = [
            row["faithfulness"]
            for row in rows
            if isinstance(row.get("faithfulness"), (int, float))
            and not math.isnan(row["faithfulness"])
        ]
        valid_answer_relevancy = [
            row["answer_relevancy"]
            for row in rows
            if isinstance(row.get("answer_relevancy"), (int, float))
            and not math.isnan(row["answer_relevancy"])
        ]
        summary = {
            "num_questions": len(rows),
            "judge_model": args.judge_model,
            "faithfulness": mean(valid_faithfulness) if valid_faithfulness else None,
            "answer_relevancy": mean(valid_answer_relevancy) if valid_answer_relevancy else None,
            "faithfulness_scored": len(valid_faithfulness),
            "answer_relevancy_scored": len(valid_answer_relevancy),
        }

        report = {
            "summary": summary,
            "rows": rows,
        }

        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report, indent=2))

        print(json.dumps(summary, indent=2))
        print(f"Full report written to {output_path}")
    finally:
        weaviate_client.close()


if __name__ == "__main__":
    main()
