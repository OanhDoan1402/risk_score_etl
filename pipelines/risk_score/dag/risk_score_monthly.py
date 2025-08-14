from airflow.models import DAG
from airflow.operators.empty import EmptyOperator
from datetime import datetime

with DAG(
    dag_id= "risk_score_monthly",
    start_date=datetime(2025, 1, 1),
    schedule = None,
    catchup = False,
    params = {"run_month":None},
    tags = ["risk_score"],
) as dag:
    start = EmptyOperator(task_id="start")