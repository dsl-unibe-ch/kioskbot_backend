"""Download the latest processed ETL workbook from Azure Blob Storage."""

from __future__ import annotations

import argparse
import logging
import os
from pathlib import Path

from azure.storage.blob import BlobServiceClient

# Use the development environment when the script is run directly and ENV
# has not already been set by the caller.
os.environ.setdefault("ENV", "dev")

from app.config import settings

logger = logging.getLogger(__name__)

def download_latest_processed_data(
    customer_name: str,
    output_root: Path,
    environment: str = "dev",
) -> tuple[Path, str]:
    """Download the latest processed ETL workbook for a customer.

    ETL artefacts are stored in Azure using the path structure:

        <environment>/<customer_name>/<run_timestamp>/processed_data.xlsx

    The function finds all completed ETL runs containing a
    ``processed_data.xlsx`` file, selects the largest numeric run timestamp,
    downloads the workbook, and preserves the same directory structure
    locally.

    Args:
        customer_name: Customer whose ETL output should be downloaded.
        output_root: Local root directory under which the Azure path structure
            will be recreated.
        environment: Azure blob prefix, for example ``dev`` or ``prod``.

    Returns:
        A tuple containing:
        - the local path of the downloaded workbook;
        - the ETL run timestamp as a string.

    Raises:
        FileNotFoundError: If no processed workbook exists for the customer.
    """
    # Authenticate using the storage-account connection string from the
    # environment-specific application settings.
    blob_service_client = BlobServiceClient.from_connection_string(
        settings.AZURE_STORAGE_ACCOUNT_PRIMARY_CONNECTION_STRING
    )
    container_client = blob_service_client.get_container_client(
        settings.AZURE_CONTAINER_STORAGE_ETL_FILES_NAME
    )

    # Restrict the Azure listing operation to this environment and customer.
    blob_prefix = f"{environment}/{customer_name}/"
    processed_data_blobs: list[tuple[int, str]] = []

    for blob in container_client.list_blobs(name_starts_with=blob_prefix):
        # Only completed post-processing outputs are relevant.
        if blob.name.endswith("/processed_data.xlsx"):
            # Example blob name:
            # dev/quality/1773140329/processed_data.xlsx
            relative_blob_path = blob.name.removeprefix(blob_prefix)
            run_timestamp = int(relative_blob_path.split("/", 1)[0])
            processed_data_blobs.append((run_timestamp, blob.name))

    if not processed_data_blobs:
        message = f"No processed_data.xlsx found under '{blob_prefix}'."
        raise FileNotFoundError(message)

    # The ETL run folder is a Unix timestamp, so the largest value represents
    # the most recent completed run.
    latest_run_timestamp, latest_blob_name = max(processed_data_blobs)

    # Recreate the Azure blob path locally:
    # tests/data/dev/quality/1773140329/processed_data.xlsx
    output_path = (
        output_root
        / environment
        / customer_name
        / str(latest_run_timestamp)
        / "processed_data.xlsx"
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # Download the workbook as binary data and write it to the local path.
    blob_client = container_client.get_blob_client(latest_blob_name)
    output_path.write_bytes(blob_client.download_blob().readall())

    return output_path, str(latest_run_timestamp)


def parse_args() -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(
        description="Download the latest processed ETL workbook from Azure."
    )
    parser.add_argument(
        "--customer-name",
        required=True,
        help="Customer name, for example quality or innovation.",
    )
    parser.add_argument(
        "--environment",
        default=os.environ.get("ENV", "dev"),
        help="ETL environment prefix, for example dev or prod.",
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
    """Download the latest workbook requested through the CLI."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    args = parse_args()

    output_path, run_timestamp = download_latest_processed_data(
        customer_name=args.customer_name,
        output_root=args.output_root,
        environment=args.environment,
    )

    logger.info(
        "Downloaded ETL run %s to '%s'.",
        run_timestamp,
        output_path,
    )


if __name__ == "__main__":
    main()
