from airflow import DAG
from airflow.models import Variable
from airflow.operators.empty import EmptyOperator
from airflow.operators.python import ShortCircuitOperator
from airflow.operators.trigger_dagrun import TriggerDagRunOperator
from datetime import datetime,date,timedelta
from airflow.operators.python import PythonOperator
from airflow.providers.microsoft.mssql.hooks.mssql import MsSqlHook
import sys
import os

sys.path.append(os.path.join(os.path.dirname(__file__), '..','workflow'))

# Sửa import path - dùng string để tránh lỗi syntax
import importlib.util

# Import DataExtractor
spec1 = importlib.util.spec_from_file_location(
    "DataExtractor", 
    os.path.join(os.path.dirname(__file__), '..', 'workflow', '01_extract_133_to_41', 'main.py')
)
module1 = importlib.util.module_from_spec(spec1)
spec1.loader.exec_module(module1)
DataExtractor = module1.DataExtractor

# Import CompanyTargetUpdater
spec2 = importlib.util.spec_from_file_location(
    "CompanyTargetUpdater", 
    os.path.join(os.path.dirname(__file__), '..', 'workflow', '03_company_target', 'main.py')
)
module2 = importlib.util.module_from_spec(spec2)
spec2.loader.exec_module(module2)
CompanyTargetUpdater = module2.CompanyTargetUpdater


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

def extract_data_133_to_41(**context):
    """Task để extract data từ database 133 về 41"""
    try:
        conn133 = MsSqlHook(mssql_conn_id="conn_133").get_conn()
        conn41 = MsSqlHook(mssql_conn_id="conn_41").get_conn()

        extractor = DataExtractor()
        extractor.connect_databases(conn133, conn41)

        extractor.extract_all_tables()
        return "Extract dữ liệu thành công"
    except Exception as e:
        raise Exception(f"Lỗi khi extract dữ liệu: {e}")
    
    
def update_company_target(**context):
    """Task 3: Cập nhật Company Target"""
    try:
        conn133 = MsSqlHook(mssql_conn_id="conn_133").get_conn()
        conn41 = MsSqlHook(mssql_conn_id="conn_41").get_conn()

        updater = CompanyTargetUpdater()
        updater.connect_databases(conn133, conn41)

        company_target = updater.update_company_target()
        updater.save_to_database(company_target)
        return f"Cập nhật Company Target thành công {len(company_target)} bản ghi"
    except Exception as e:
        raise Exception(f"Lỗi khi cập nhật Company Target: {e}")






with DAG(
    dag_id = "risk_score_launcher",
    start_date = datetime(2025,1,1),
    schedule = "0 7 * * *",   # kiểm tra hàng ngày 07:00
    catchup = False,
    tags=["risk_score","control"],
    ) as dag:

    # gate: kiểm tra điều kiện của trigger
    gate = ShortCircuitOperator(
        task_id = "gate",
        python_callable = should_trigger,
    )

    # start task
    start = EmptyOperator(task_id="start")

    # Task 1: extract bảng từ 133 về 41
    extract_data = PythonOperator(
        task_id = "extract_133_to_41",
        python_callable = extract_data_133_to_41,
        dag=dag
    )

    #Task 3: Cập nhật company target
    update_company_target = PythonOperator(
        task_id = "update_company_target",
        python_callable = update_company_target,
        dag=dag
    )

    # Trigger 
    launch = TriggerDagRunOperator(
        task_id = "trigger_monthly",
        trigger_dag_id = "risk_score_monthly",
        conf={"run_month":build_run_month()},
        reset_dag_run = True,
        wait_for_completion=False,
    )

    done=EmptyOperator(task_id="done")


    # Dependencies
    gate >> start >> extract_data >> update_company_target >> launch >> done



