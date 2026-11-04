"""Generate local prompt-review datasets for answerable Q&A generation."""

from __future__ import annotations

import argparse
import csv
import json
import logging
from pathlib import Path

import pandas as pd
from openai import AzureOpenAI
from pydantic import BaseModel

from app.config import Settings

logger = logging.getLogger("prompt-review-dataset-generator")
logger.setLevel(logging.DEBUG)
logger.propagate = False
_handler = logging.StreamHandler()
_handler.setLevel(logging.DEBUG)
_handler.setFormatter(logging.Formatter("%(levelname)s: %(message)s"))
logger.addHandler(_handler)

NUMBER_OF_QUESTIONS = 100
MAX_CHARS_PER_CHUNK = 750_000

PROMPT_PATH = Path("tests/data/prompt_review/answerable_questions_prompt.txt")
PROMPT_REVIEW_ROOT = Path("tests/data/prompt_review")


class QuestionAnswer(BaseModel):
    """Answerable question with ground-truth answer and supporting sentences."""

    question: str
    answer: str
    supporting_sentences: list[str] = []


class QuestionAnswerList(BaseModel):
    """List of answerable Q&A pairs."""

    questions_answers: list[QuestionAnswer]


def make_client(config: Settings) -> AzureOpenAI:
    """Create Azure OpenAI client."""
    return AzureOpenAI(
        azure_endpoint=config.AZURE_OPENAI_ENDPOINT,
        api_key=config.AZURE_OPENAI_PRIMARY_KEY,
        api_version=config.AZURE_OPENAI_CHAT_API_VERSION,
    )


def split_into_chunks(texts: list[str], max_chars: int) -> list[str]:
    """Split document rows into chunks below the character limit."""
    chunks: list[str] = []
    current: list[str] = []
    current_len = 0

    for text in texts:
        text_len = len(text) + 2

        if current_len + text_len > max_chars and current:
            chunks.append("\n\n".join(current))
            current = [text]
            current_len = text_len
        else:
            current.append(text)
            current_len += text_len

    if current:
        chunks.append("\n\n".join(current))

    return chunks


def next_prompt_run_dir(review_root: Path) -> Path:
    """Return the next incremental prompt-review run directory."""
    existing_runs = [
        int(path.name.removeprefix("run_"))
        for path in review_root.glob("run_*")
        if path.name.removeprefix("run_").isdigit()
    ]
    next_run = max(existing_runs, default=0) + 1
    return review_root / f"run_{next_run:03d}"


def load_prompt_template() -> str:
    """Load the prompt template used for question generation."""
    if not PROMPT_PATH.exists():
        message = f"Prompt file not found: {PROMPT_PATH}"
        raise FileNotFoundError(message)

    return PROMPT_PATH.read_text(encoding="utf-8")


def generate_from_chunk(text: str, *, client: AzureOpenAI, config: Settings, prompt_template: str, n_questions: int,) -> list[dict]:
    """Generate Q&A cases from one text chunk."""
    prompt = prompt_template.format(n_questions=n_questions)

    completion = client.beta.chat.completions.parse(
        model=config.AZURE_OPENAI_CHAT_DEPLOYMENT,
        messages=[
            {"role": "system", "content": prompt},
            {"role": "user", "content": text},
        ],
        response_format=QuestionAnswerList,
        temperature=0,
    )

    parsed = completion.choices[0].message.parsed
    if parsed is None:
        return []

    return [
        {
            "question": qa.question,
            "groundtruth_answer": qa.answer,
            "supporting_sentences": qa.supporting_sentences,
        }
        for qa in parsed.questions_answers
    ]


def generate_answerable_questions(texts: list[str], *, client: AzureOpenAI, config: Settings, prompt_template: str) -> list[dict]:
    """Generate answerable Q&A pairs from document texts."""
    chunks = split_into_chunks(texts, MAX_CHARS_PER_CHUNK)
    total_chars = sum(len(chunk) for chunk in chunks)
    questions_per_chunk = [
        max(1, round(NUMBER_OF_QUESTIONS * len(chunk) / total_chars))
        for chunk in chunks
    ]

    logger.info(
        "Generating Q&A from %d chunk(s), %d total requested questions",
        len(chunks),
        sum(questions_per_chunk),
    )

    all_cases: list[dict] = []
    for i, (chunk, n_questions) in enumerate(zip(chunks, questions_per_chunk), 1):
        logger.info(
            "Processing chunk %d/%d (%d chars, %d questions)",
            i,
            len(chunks),
            len(chunk),
            n_questions,
        )
        cases = generate_from_chunk(
            chunk,
            client=client,
            config=config,
            prompt_template=prompt_template,
            n_questions=n_questions,
        )
        all_cases.extend(cases)
        logger.info(
            "Chunk %d: got %d questions; total so far: %d",
            i,
            len(cases),
            len(all_cases),
        )

    return all_cases


def add_metadata(cases: list[dict], metadata: dict) -> list[dict]:
    """Add generation metadata to all cases."""
    return [{**case, "metadata": metadata} for case in cases]

def metadata_from_source_path(source_path: Path) -> tuple[str, str, str]:
    """Extract environment, customer name, and timestamp from source path."""
    parts = source_path.parts

    try:
        data_index = parts.index("data")
        environment = parts[data_index + 1]
        customer_name = parts[data_index + 2]
        run_timestamp = parts[data_index + 3]
    except (ValueError, IndexError) as error:
        message = (
            "Expected source path format: "
            "tests/data/<environment>/<customer_name>/<run_timestamp>/"
            "processed_data.xlsx"
        )
        raise ValueError(message) from error

    return environment, customer_name, run_timestamp


def write_jsonl(cases: list[dict], output_path: Path) -> None:
    """Write generated cases as JSONL."""
    with output_path.open("w", encoding="utf-8") as file:
        for case in cases:
            file.write(json.dumps(case, ensure_ascii=False) + "\n")


def write_review_csv(cases: list[dict], output_path: Path) -> None:
    """Write a simple CSV file for manual prompt review."""
    fieldnames = [
        "question",
        "groundtruth_answer",
        "supporting_sentences",
        "comment",
    ]

    with output_path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()

        for case in cases:
            writer.writerow(
                {
                    "question": case["question"],
                    "groundtruth_answer": case["groundtruth_answer"],
                    "supporting_sentences": " | ".join(
                        case.get("supporting_sentences", [])
                    ),
                    "comment": "",
                }
            )


def parse_args() -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(
        description="Generate local prompt-review Q&A dataset."
    )
    parser.add_argument(
        "--source-path",
        type=Path,
        required=True,
        help=(
            "Path to the selected processed workbook, for example "
            "tests/data/dev/quality/1773869498/processed_data.xlsx."
        ),
    )
    return parser.parse_args()


def main() -> None:
    """Generate a local prompt-review dataset."""
    args = parse_args()
    source_path = args.source_path
    environment, customer_name, run_timestamp = metadata_from_source_path(source_path)

    config = Settings()  # type: ignore[call-arg]

    run_dir = next_prompt_run_dir(PROMPT_REVIEW_ROOT)
    run_dir.mkdir(parents=True, exist_ok=False)

    prompt_template = load_prompt_template()
    run_prompt_path = run_dir / "prompt.txt"
    run_prompt_path.write_text(prompt_template, encoding="utf-8")

    logger.info("Reading source: %s", source_path)
    if not source_path.exists():
        message = f"Source workbook not found: {source_path}"
        raise FileNotFoundError(message)

    df = pd.read_excel(source_path)

    if "text" not in df.columns:
        message = (
            f"Expected a 'text' column in {source_path}, found: {list(df.columns)}"
        )
        raise ValueError(message)

    texts = df["text"].dropna().astype(str).tolist()
    total_chars = sum(len(text) for text in texts)
    logger.info("Loaded %d rows, total text length: %d chars", len(texts), total_chars)

    client = make_client(config)
    cases = generate_answerable_questions(
        texts,
        client=client,
        config=config,
        prompt_template=prompt_template,
    )

    metadata = {
        "customer_name": customer_name,
        "environment": environment,
        "run_timestamp": run_timestamp,
        "source_path": str(source_path),
        "prompt_run": run_dir.name,
        "prompt_path": str(run_prompt_path),
    }

    cases = add_metadata(cases, metadata)

    jsonl_path = run_dir / "generated_answerable_questions.jsonl"
    review_csv_path = run_dir / "review.csv"

    write_jsonl(cases, jsonl_path)
    write_review_csv(cases, review_csv_path)

    logger.info("Generated %d cases", len(cases))
    logger.info("Written JSONL: %s", jsonl_path)
    logger.info("Written review CSV: %s", review_csv_path)
    logger.info("Prompt snapshot: %s", run_prompt_path)
    logger.info("Done")


if __name__ == "__main__":
    main()
