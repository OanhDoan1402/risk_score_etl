from airflow import DAG
from airflow.models import Variable
from airflow.operators.empty import EmptyOperator
from airflow.operators.python import ShortCircuitOperator
from airflow.operators.trigger_dagrun import TriggerDagRunOperator 
from datetime import datetime,date,timedelta


def should_trigger():
    mode = Variable.get("risk_score_run_mode", default_var="manual")
    auto_day = int(Variable.get("risk_score_auto_day_of_month", default_var="5"))
    return mode == "auto" and date.today().day == auto_day

def build_run_month():
    default_rm =  Variable.get("risk_score_default_run_month",default_var="prev_month")
    today = date.today()
    y, m = (today.year, today.month - 1) if default_rm == "prev_month" else (today.year,today.month)
    if m == 0: y, m = y-1,12
    return f"{y:04d}-{m:02d}"

with DAG(
    dag_id = "risk_score_launcher",
    start_date = datetime(2025,1,1),
    schedule = "0 7 * * *",   # kiểm tra hàng ngày 07:00
    catchup = False,
    tags=["risk_score","control"],
    ) as dag:
    gate = ShortCircuitOperator(
        task_id = "gate",
        python_callable = should_trigger,
    )
    launch = TriggerDagRunOperator(
        task_id = "trigger_monthly",
        trigger_dag_id = "risk_score_monthly",
        conf={"run_month":build_run_month()},
        reset_dag_run = True,
        wait_for_completion=False,
    )
    done=EmptyOperator(task_id="done")
    gate >> launch >> done



