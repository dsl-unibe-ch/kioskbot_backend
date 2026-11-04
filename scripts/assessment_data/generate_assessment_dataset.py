"""Generate answerable Q&A assessment dataset from knowledge base."""

import argparse
import json
import logging
from pathlib import Path

import pandas as pd
from langfuse._client.client import Langfuse as LangfuseClient
from openai import AzureOpenAI
from pydantic import BaseModel

from app.config import Settings
from tests.dataset_config import (
    generated_answerable_questions_path,
    langfuse_answerable_dataset_name,
)

logger = logging.getLogger("assessment-dataset-generator")
logger.setLevel(logging.DEBUG)
logger.propagate = False
_handler = logging.StreamHandler()
_handler.setLevel(logging.DEBUG)
_handler.setFormatter(logging.Formatter("%(levelname)s: %(message)s"))
logger.addHandler(_handler)

NUMBER_OF_QUESTIONS = 100
# Stay well under the 272K token model limit
# (~4 chars/token, leave room for prompt + response)
MAX_CHARS_PER_CHUNK = 750_000

# This path returns the selected prompt to generate the Q&A answerable dataset
PROMPT_PATH = Path("tests/data/prompt_review/run_008/prompt.txt")


class QuestionAnswer(BaseModel):
    """Answerable question with ground-truth answer and supporting sentences."""

    question: str
    answer: str
    supporting_sentences: list[str] = []


class QuestionAnswerList(BaseModel):
    """List of answerable Q&A pairs."""

    questions_answers: list[QuestionAnswer]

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

def make_client(config: Settings) -> AzureOpenAI:
    """Create Azure OpenAI client."""
    return AzureOpenAI(
        azure_endpoint=config.AZURE_OPENAI_ENDPOINT,
        api_key=config.AZURE_OPENAI_PRIMARY_KEY,
        api_version=config.AZURE_OPENAI_CHAT_API_VERSION,
    )


def _split_into_chunks(texts: list[str], max_chars: int) -> list[str]:
    """Split document rows into chunks below the character limit."""
    chunks: list[str] = []
    current: list[str] = []
    current_len = 0
    for text in texts:
        text_len = len(text) + 2  # +2 for the "\n\n" separator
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


def _generate_from_chunk(text: str, *, client: AzureOpenAI, config: Settings, prompt_template: str, n_questions: int) -> list[dict]:
    """Call the LLM for a single text chunk."""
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
    chunks = _split_into_chunks(texts, MAX_CHARS_PER_CHUNK)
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
            "Processing chunk %d/%d (%d chars, %d questions)...",
            i,
            len(chunks),
            len(chunk),
            n_questions,
        )
        cases = _generate_from_chunk(
            chunk,
            client=client,
            config=config,
            prompt_template=prompt_template,
            n_questions=n_questions,
        )
        all_cases.extend(cases)
        logger.info(
            "Chunk %d: got %d questions (total so far: %d)",
            i,
            len(cases),
            len(all_cases),
        )
    return all_cases


def upload_to_langfuse(cases: list[dict], *, customer_name: str, run_timestamp: str, dataset_name: str, config: Settings) -> None:
    """Upload answerable Q&A cases to a Langfuse dataset."""
    langfuse = LangfuseClient(
        public_key=config.LANGFUSE_PUBLIC_KEY,
        secret_key=config.LANGFUSE_API_KEY,
        host=config.LANGFUSE_HOST,
    )
    langfuse.create_dataset(
        name=dataset_name,
        description=(
            f"Answerable Q&A pairs generated from the {customer_name} knowledge base."
        ),
    )
    logger.info("Created Langfuse dataset '%s'", dataset_name)

    for case in cases:
        langfuse.create_dataset_item(
            dataset_name=dataset_name,
            input={"question": case["question"]},
            expected_output={"groundtruth_answer": case["groundtruth_answer"]},
            metadata={"customer_name": customer_name, "run_timestamp": run_timestamp},
        )
    langfuse.flush()
    logger.info("Uploaded %d cases to Langfuse dataset '%s'", len(cases), dataset_name)


def main() -> None:
    """Generate and upload an answerable Q&A assessment dataset."""
    parser = argparse.ArgumentParser(
        description="Generate answerable Q&A dataset from knowledge base."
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

    args = parser.parse_args()
    source_path = args.source_path

    environment, customer_name, run_timestamp = metadata_from_source_path(source_path)
    
    config = Settings()  # type: ignore[call-arg]

    prompt_template = PROMPT_PATH.read_text(encoding="utf-8")
    logger.info("Using prompt: %s", PROMPT_PATH)

    output_path = generated_answerable_questions_path(customer_name)
    dataset_name = langfuse_answerable_dataset_name(
        customer_name,
        run_timestamp,
    )

    logger.info(
    "source path with environment=%s, customer=%s, timestamp=%s",
    environment,
    customer_name,
    run_timestamp,
)

    df = pd.read_excel(source_path)
    if "text" not in df.columns:
        message = (
            f"Expected a 'text' column in {source_path}, found: {list(df.columns)}"
        )
        raise ValueError(message)

    texts = df["text"].dropna().astype(str).tolist()
    total_chars = sum(len(t) for t in texts)
    logger.info("Loaded %d rows, total text length: %d chars", len(texts), total_chars)

    client = make_client(config)
    cases = generate_answerable_questions(
        texts, client=client, config=config, prompt_template=prompt_template
    )
    logger.info("Generated %d answerable questions", len(cases))

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as f:
        for case in cases:
            f.write(json.dumps(case, ensure_ascii=False) + "\n")
    logger.info("Written: %s", output_path)

    logger.info("Uploading to Langfuse dataset '%s'", dataset_name)
    upload_to_langfuse(
        cases,
        customer_name=customer_name,
        run_timestamp=run_timestamp,
        dataset_name=dataset_name,
        config=config,
    )
    logger.info("Done")


if __name__ == "__main__":
    main()
