"""Download a selected processed ETL workbook from Azure Blob Storage."""

from __future__ import annotations

import argparse
import logging
import os
from pathlib import Path

from azure.storage.blob import BlobServiceClient

# Use the development environment as default if not set otherwise
os.environ.setdefault("ENV", "dev")

from app.config import settings

logger = logging.getLogger(__name__)


def download_processed_data(blob_path: str, output_root: Path) -> Path:
    """Download a selected processed ETL workbook.

    The selected Azure blob path should have the structure:
        <environment>/<customer_name>/<run_timestamp>/processed_data.xlsx

    Example:
        dev/quality/1773140329/processed_data.xlsx

    The same path structure is recreated locally under ``output_root``.

    Returns:
        The local path of the downloaded workbook.
    """
    blob_service_client = BlobServiceClient.from_connection_string(
        settings.AZURE_STORAGE_ACCOUNT_PRIMARY_CONNECTION_STRING
    )
    container_client = blob_service_client.get_container_client(
        settings.AZURE_CONTAINER_STORAGE_ETL_FILES_NAME
    )

    blob_client = container_client.get_blob_client(blob_path)

    if not blob_client.exists():
        message = f"Blob not found: {blob_path}. " "Expected format: <environment>/<customer_name>/<run_timestamp>/processed_data.xlsx"
        raise FileNotFoundError(message)

    output_path = output_root / blob_path
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(blob_client.download_blob().readall())

    return output_path


def parse_args() -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(
        description="Download a selected processed ETL workbook from Azure."
    )
    parser.add_argument(
        "--blob-path",
        required=True,
        help=(
            "Full Azure blob path, for example "
            "dev/quality/1773140329/processed_data.xlsx."
        ),
    )
    parser.add_argument(
        "--output-root",
        type=Path,
        default=Path("tests/data"),
        help=(
            "Local root directory under which the Azure path structure is "
            "recreated. Defaults to tests/data."
        ),
    )
    return parser.parse_args()


def main() -> None:
    """Download the selected workbook requested through the CLI."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    args = parse_args()

    output_path = download_processed_data(
        blob_path=args.blob_path,
        output_root=args.output_root,
    )

    logger.info("Downloaded '%s' to '%s'.", args.blob_path, output_path)


if __name__ == "__main__":
    main()