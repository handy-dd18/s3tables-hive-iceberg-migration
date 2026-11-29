import json
import statistics
import subprocess
import time
from datetime import datetime
from functools import cache
from pathlib import Path

import boto3

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
RESULTS_DIR = ROOT / "results"
REPORT_PREFIX = "migration-reports/"
FINISHED = {"succeeded", "failed", "cancelled"}


@cache
def config():
    out = subprocess.run(
        ["terraform", f"-chdir={ROOT / 'terraform'}", "output", "-json", "config"],
        check=True, capture_output=True, text=True,
    ).stdout
    return json.loads(out)


@cache
def client(service):
    return boto3.client(service, region_name=config()["region"])


def now():
    return datetime.now().strftime("%H:%M:%S")


def save(name, value):
    """レスポンスを表示して results/ にも保存する"""
    if isinstance(value, dict):
        value = {k: v for k, v in value.items() if k != "ResponseMetadata"}
    text = json.dumps(value, indent=2, ensure_ascii=False, default=str)
    path = RESULTS_DIR / f"{datetime.now():%Y%m%d-%H%M%S}_{name}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    print(text)
    print(f"-> {path.relative_to(ROOT)}")


# --- S3 / Athena ---

def upload_dir(local_dir, prefix):
    files = sorted(Path(local_dir).rglob("*.parquet"))
    for f in files:
        key = prefix + f.relative_to(local_dir).as_posix()
        client("s3").upload_file(str(f), config()["source_bucket"], key)
    size = sum(f.stat().st_size for f in files)
    print(f"uploaded {len(files)} files, {size:,} bytes -> {prefix}")


def run_query(sql, catalog="AwsDataCatalog", database=None):
    athena = client("athena")
    query_id = athena.start_query_execution(
        QueryString=sql,
        QueryExecutionContext={"Catalog": catalog, "Database": database or config()["glue_database"]},
        WorkGroup=config()["workgroup"],
    )["QueryExecutionId"]
    while True:
        execution = athena.get_query_execution(QueryExecutionId=query_id)["QueryExecution"]
        status = execution["Status"]
        if status["State"] in ("SUCCEEDED", "FAILED", "CANCELLED"):
            break
        time.sleep(1)
    if status["State"] != "SUCCEEDED":
        raise RuntimeError(f"{status['State']}: {status.get('StateChangeReason', '')}")
    return execution


def query(sql, **context):
    """クエリを実行して結果を表示する。失敗してもエラー内容を表示して続行する"""
    print(f"\n{sql.strip()}")
    try:
        execution = run_query(sql, **context)
    except RuntimeError as e:
        print(e)
        return
    pages = client("athena").get_paginator("get_query_results").paginate(
        QueryExecutionId=execution["QueryExecutionId"]
    )
    for page in pages:
        for row in page["ResultSet"]["Rows"]:
            print(" | ".join(col.get("VarCharValue", "NULL") for col in row["Data"]))


def dest_context():
    return {"catalog": f"s3tablescatalog/{config()['table_bucket']}", "database": config()["namespace"]}


def dest_query(sql):
    query(sql, **dest_context())


def repair(table):
    query(f"MSCK REPAIR TABLE {table}")


def show_files(table):
    dest_query(
        f'SELECT file_path, record_count, file_size_in_bytes FROM "{table}$files" ORDER BY file_path'
    )


def bench(table, label, source, queries, runs=5):
    context = {} if source == "hive" else dest_context()
    path = RESULTS_DIR / "bench.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text("label,query,run,engine_ms,scanned_bytes,reused,query_id\n")
    for name, sql in queries.items():
        times, scanned = [], []
        for run in range(1, runs + 1):
            execution = run_query(sql.format(table=table), **context)
            stats = execution["Statistics"]
            times.append(stats["EngineExecutionTimeInMillis"])
            scanned.append(stats["DataScannedInBytes"])
            reused = stats.get("ResultReuseInformation", {}).get("ReusedPreviousResult")
            with path.open("a") as f:
                f.write(f"{label},{name},{run},{times[-1]},{scanned[-1]},{reused},"
                        f"{execution['QueryExecutionId']}\n")
        print(f"{label} {name}: median {statistics.median(times)} ms, "
              f"scanned {statistics.median(scanned):,} bytes")


# --- テーブル移行 ---

def migration_output():
    return {
        "bucket": f"arn:aws:s3:::{config()['report_bucket']}",
        "prefixes": {
            "tableCompatibilityReport": REPORT_PREFIX,
            "objectCompatibilityReport": REPORT_PREFIX,
            "objectMigrationReport": REPORT_PREFIX,
        },
    }


def table_arn(table):
    return client("s3tables").get_table(
        tableBucketARN=config()["table_bucket_arn"], namespace=config()["namespace"], name=table
    )["tableARN"]


def start_migration(source_table, dest_table, review=False, policies=None):
    params = {
        "roleARN": config()["role_arn"],
        "destinationTable": {
            "tableBucketARN": config()["table_bucket_arn"],
            "namespace": config()["namespace"],
            "name": dest_table,
        },
        "sourceType": "glueTable",
        "source": {"glueTable": {
            "catalogId": config()["account_id"],
            "databaseName": config()["glue_database"],
            "tableName": source_table,
        }},
        "reviewMigrationPlan": review,
        "migrationOutput": migration_output(),
    }
    if policies:
        params["dataMigration"] = {"migrationPolicies": policies}
    migration_id = client("s3tables").start_table_migration(**params)["migrationId"]
    print(f"migrationId: {migration_id}")
    return wait_migration(migration_id, stop={"pendingReview"} if review else set())


def sync_migration(dest_table):
    migration_id = client("s3tables").sync_table_migration(
        roleARN=config()["role_arn"],
        tableARN=table_arn(dest_table),
        migrationOutput=migration_output(),
    )["migrationId"]
    print(f"migrationId: {migration_id}")
    return wait_migration(migration_id)


def approve_migration(migration_id):
    client("s3tables").update_table_migration(migrationId=migration_id, requestedState="queued")
    return wait_migration(migration_id)


def wait_migration(migration_id, stop=frozenset(), interval=10):
    last = None
    while True:
        res = client("s3tables").get_table_migration(migrationId=migration_id)
        if res["state"] != last:
            last = res["state"]
            print(f"{now()} {last}")
        # 承認直後は pendingReview が返ることがあるため、止める状態は呼び出し側が指定する
        if last in FINISHED | set(stop):
            break
        time.sleep(interval)
    save(f"migration_{res['name']}_{res['type']}_{res['state']}", res)
    download_reports(migration_id)
    return res


def download_reports(migration_id):
    bucket = config()["report_bucket"]
    pages = client("s3").get_paginator("list_objects_v2").paginate(
        Bucket=bucket, Prefix=f"{REPORT_PREFIX}{migration_id}/"
    )
    for page in pages:
        for obj in page.get("Contents", []):
            path = RESULTS_DIR / "reports" / obj["Key"].removeprefix(REPORT_PREFIX)
            path.parent.mkdir(parents=True, exist_ok=True)
            client("s3").download_file(bucket, obj["Key"], str(path))
            print(f"report: {path.relative_to(ROOT)}")


def list_migrations():
    res = client("s3tables").list_table_migrations(tableBucketARN=config()["table_bucket_arn"])
    save("list_migrations", res)


def complete_migration(dest_table):
    client("s3tables").complete_table_migration(tableARN=table_arn(dest_table))
    print(f"{now()} completed: {dest_table}")


def show_table(table):
    save(f"get_table_{table}", client("s3tables").get_table(tableArn=table_arn(table)))
