"""Единый Airflow DAG: prepare -> train -> evaluate -> validate -> publish."""
from datetime import datetime, timedelta

try:  # Airflow 2.x
    from airflow.operators.bash import BashOperator
except ImportError:  # Airflow 3.x
    from airflow.providers.standard.operators.bash import BashOperator

from airflow import DAG

PROJECT_DIR = "/opt/project"
PYTHON = "python"

default_args = {
    "owner": "ml_lifecycle",
    "depends_on_past": False,
    "retries": 1,
    "retry_delay": timedelta(seconds=30),
}

with DAG(
    dag_id="course_support_pipeline",
    description="ML lifecycle pipeline: prepare -> train -> evaluate -> validate -> publish",
    schedule=None,
    start_date=datetime(2026, 12, 15),
    catchup=False,
    default_args=default_args,
    tags=["ml", "lifecycle", "course-support"],
) as dag:
    t_prepare = BashOperator(
        task_id="prepare",
        bash_command=f"cd {PROJECT_DIR} && {PYTHON} pipeline/run_pipeline.py --step prepare",
    )
    t_train = BashOperator(
        task_id="train",
        bash_command=f"cd {PROJECT_DIR} && {PYTHON} pipeline/run_pipeline.py --step train",
    )
    t_evaluate = BashOperator(
        task_id="evaluate",
        bash_command=f"cd {PROJECT_DIR} && {PYTHON} pipeline/run_pipeline.py --step evaluate",
    )
    t_validate = BashOperator(
        task_id="validate",
        bash_command=f"cd {PROJECT_DIR} && {PYTHON} pipeline/run_pipeline.py --step validate",
    )
    t_publish = BashOperator(
        task_id="publish",
        bash_command=f"cd {PROJECT_DIR} && {PYTHON} pipeline/run_pipeline.py --step publish",
    )

    t_prepare >> t_train >> t_evaluate >> t_validate >> t_publish
