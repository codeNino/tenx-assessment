import argparse
import json
from pathlib import Path
from statistics import mean

from datasets import Dataset
from ragas import evaluate
from ragas.metrics.collections import answer_relevancy, faithfulness

from internal.core.factory import embeddings, llm, service, weaviate_client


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

    for item in items:
        question = item["question"]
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
    args = parser.parse_args()

    question_path = Path(args.questions)
    output_path = Path(args.output)

    questions = load_questions(question_path)
    dataset = build_dataset(questions)

    result = evaluate(
        dataset=dataset,
        metrics=[faithfulness, answer_relevancy],
        llm=llm,
        embeddings=embeddings,
        show_progress=True,
    )

    rows = result.to_pandas().to_dict(orient="records")
    summary = {
        "num_questions": len(rows),
        "faithfulness": mean(row["faithfulness"] for row in rows),
        "answer_relevancy": mean(row["answer_relevancy"] for row in rows),
    }

    report = {
        "summary": summary,
        "rows": rows,
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, indent=2))

    print(json.dumps(summary, indent=2))
    print(f"Full report written to {output_path}")

    weaviate_client.close()


if __name__ == "__main__":
    main()
