"""記事3: 移行前後のクエリ性能とコンパクション"""
import argparse
import random

import common
from datagen import make_rows, write

TABLE = "orders_large"
PREFIX = f"hive/{TABLE}/"
SMALL_DIR = common.DATA_DIR / "orders_small"
QUERIES = {
    "Q1": "SELECT count(*) FROM {table}",
    "Q2": "SELECT sum(amount) FROM {table}",
    "Q3": "SELECT status, count(*), sum(amount) FROM {table} WHERE dt = '2026-11-02' GROUP BY status",
    "Q4": "SELECT * FROM {table} WHERE order_id = {target_id}",
}


def generate(out, rows_per_file, files_per_partition):
    random.seed(0)
    order_id = 1
    for dt in ["2026-11-01", "2026-11-02", "2026-11-03"]:
        for i in range(files_per_partition):
            write(out / f"dt={dt}" / f"part-{i:03d}.parquet", make_rows(order_id, rows_per_file, dt))
            order_id += rows_per_file
        print(f"generated: dt={dt}")
    for i in range(10):
        write(SMALL_DIR / f"part-{i:03d}.parquet",
              make_rows(100_000_001 + i * 1000, 1000, "2026-11-04"))


def setup(args):
    out = common.DATA_DIR / TABLE
    generate(out, args.rows_per_file, args.files_per_partition)
    common.upload_dir(out, PREFIX)
    common.repair(TABLE)


def start(args):
    common.start_migration(TABLE, TABLE)


def build_queries():
    total = common.run_query(f"SELECT max(order_id) FROM {TABLE} WHERE dt <= '2026-11-03'")
    rows = common.client("athena").get_query_results(QueryExecutionId=total["QueryExecutionId"])
    # Q4 は中央付近の order_id を検索する
    target_id = int(rows["ResultSet"]["Rows"][1]["Data"][0]["VarCharValue"]) // 2
    return {k: v.replace("{target_id}", str(target_id)) for k, v in QUERIES.items()}


def bench(args):
    common.bench(TABLE, [(args.label, args.source)], build_queries(), args.runs)


def bench_pair(args):
    """移行元と移行先を交互に計測する"""
    targets = [("pair_hive", "hive"), ("pair_migrated", "dest")]
    common.bench(TABLE, targets, build_queries(), args.runs)


def stats(args):
    common.bench_stats()


def files(args):
    common.dest_query(f'SELECT * FROM "{TABLE}$partitions"')
    common.show_files(TABLE)


def small_sync(args):
    """小さいファイルを1つ追加するたびに Sync する。アップロード済みのファイルは飛ばす"""
    s3 = common.client("s3")
    bucket = common.config()["source_bucket"]
    prefix = f"{PREFIX}dt=2026-11-04/"
    res = s3.list_objects_v2(Bucket=bucket, Prefix=prefix)
    uploaded = {obj["Key"] for obj in res.get("Contents", [])}
    for path in sorted(SMALL_DIR.glob("*.parquet")):
        key = prefix + path.name
        # 上書きすると Sync が失敗するため、同じキーには再アップロードしない
        if key in uploaded:
            print(f"skip: {path.name}")
            continue
        s3.upload_file(str(path), bucket, key)
        common.repair(TABLE)
        if common.sync_migration(TABLE)["state"] != "succeeded":
            raise SystemExit(f"sync failed: {path.name}")


def complete(args):
    common.complete_migration(TABLE)


def maintenance(args):
    params = {
        "tableBucketARN": common.config()["table_bucket_arn"],
        "namespace": common.config()["namespace"],
        "name": TABLE,
    }
    s3tables = common.client("s3tables")
    common.save("maintenance_config", s3tables.get_table_maintenance_configuration(**params))
    common.save("maintenance_status", s3tables.get_table_maintenance_job_status(**params))


def snapshots(args):
    common.dest_query(
        f'SELECT committed_at, operation, summary FROM "{TABLE}$snapshots" ORDER BY committed_at'
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(required=True)
    steps = {
        "setup": setup, "start": start, "bench": bench, "bench-pair": bench_pair, "bench-stats": stats,
        "files": files, "small-sync": small_sync,
        "complete": complete, "maintenance": maintenance, "snapshots": snapshots,
    }
    parsers = {}
    for name, func in steps.items():
        parsers[name] = sub.add_parser(name)
        parsers[name].set_defaults(func=func)
    parsers["setup"].add_argument("--rows-per-file", type=int, default=20000)
    parsers["setup"].add_argument("--files-per-partition", type=int, default=200)
    parsers["bench"].add_argument("label")
    parsers["bench"].add_argument("--source", choices=["hive", "dest"], required=True)
    parsers["bench"].add_argument("--runs", type=int, default=5)
    parsers["bench-pair"].add_argument("--runs", type=int, default=15)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
