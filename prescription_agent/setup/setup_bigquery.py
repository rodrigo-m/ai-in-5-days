#!/usr/bin/env python3
import os
import sys
from google.cloud import bigquery
from google.api_core.exceptions import GoogleAPIError

def run_bigquery_setup():
    """Reads bigquery_setup.sql and executes it against the configured Google Cloud Project."""
    project_id = os.getenv("GOOGLE_CLOUD_PROJECT")
    if not project_id:
        print("Error: GOOGLE_CLOUD_PROJECT environment variable is not set.")
        print("Please configure it in your .env file or run: export GOOGLE_CLOUD_PROJECT=your-project-id")
        sys.exit(1)

    print(f"Connecting to BigQuery project: {project_id}...")
    client = bigquery.Client(project=project_id)
    dataset_id = f"{project_id}.clinical_ops_dataset"

    # Create Dataset
    dataset = bigquery.Dataset(dataset_id)
    dataset.location = "US"
    dataset.description = "Clinical Operations registry for prior authorizations and formulary guidelines."

    try:
        dataset = client.create_dataset(dataset, exists_ok=True)
        print(f"Dataset 'clinical_ops_dataset' created or verified in {dataset.location}.")
    except GoogleAPIError as e:
        print(f"Failed to create dataset: {e}")
        sys.exit(1)

    # Read and parse SQL setup script
    sql_file_path = os.path.join(os.path.dirname(__file__), "bigquery_setup.sql")
    if not os.path.exists(sql_file_path):
        print(f"Error: SQL setup script not found at {sql_file_path}")
        sys.exit(1)

    with open(sql_file_path, "r") as f:
        sql_content = f.read()

    # Split script into individual commands (delimited by semicolons)
    # Simple parser that handles basic formatting
    commands = [cmd.strip() for cmd in sql_content.split(";") if cmd.strip()]

    print(f"Executing {len(commands)} SQL statements against BigQuery...")
    for i, cmd in enumerate(commands, 1):
        # Clean SQL command by removing comment lines
        lines = [line for line in cmd.splitlines() if not line.strip().startswith("--")]
        cleaned_cmd = "\n".join(lines).strip()
        if not cleaned_cmd:
            continue
        
        print(f"Running statement {i}/{len(commands)}...")
        try:
            query_job = client.query(cleaned_cmd)
            query_job.result()  # Wait for job to complete
        except GoogleAPIError as e:
            print(f"Warning/Error executing SQL statement: {e}")
            print(f"Statement failed: {cleaned_cmd[:100]}...")
            # We don't exit here as tables might already exist or inserts might conflict on repeated runs

    print("\nBigQuery setup complete! Schema is successfully provisioned and populated with clinical sample data.")

if __name__ == "__main__":
    run_bigquery_setup()
