"""記事2: Sync でのファイルの追加・削除・上書きと切り替え"""
import argparse
import random

import common
from datagen import make_rows, write

TABLE = "orders"
PREFIX = f"hive/{TABLE}/"
OVERWRITE_FILE = "dt=2026-11-02/part-000.parquet"
RENAMED_FILE = "dt=2026-11-02/part-000-v2.parquet"


def generate(out, add_file):
    random.seed(0)
    order_id = 1
    for dt in ["2026-11-01", "2026-11-02", "2026-11-03"]:
        for i in range(20):
            write(out / f"dt={dt}" / f"part-{i:03d}.parquet", make_rows(order_id, 500, dt))
            order_id += 500
    write(add_file, make_rows(100001, 500, "2026-11-04"))


def local_paths():
    return common.DATA_DIR / TABLE, common.DATA_DIR / "orders_add" / "part-000.parquet"


def setup():
    out, add_file = local_paths()
    generate(out, add_file)
    common.upload_dir(out, PREFIX)
    common.repair(TABLE)


def start():
    common.start_migration(TABLE, TABLE)


def run_sync():
    common.sync_migration(TABLE)


def add():
    bucket = common.config()["source_bucket"]
    common.client("s3").upload_file(str(local_paths()[1]), bucket, f"{PREFIX}dt=2026-11-04/part-000.parquet")
    common.repair(TABLE)


def delete():
    common.client("s3").delete_object(
        Bucket=common.config()["source_bucket"], Key=f"{PREFIX}dt=2026-11-01/part-000.parquet"
    )
    print("deleted: dt=2026-11-01/part-000.parquet")


def overwrite():
    bucket = common.config()["source_bucket"]
    common.client("s3").upload_file(str(local_paths()[0] / OVERWRITE_FILE), bucket, PREFIX + OVERWRITE_FILE)
    print(f"overwritten with identical content: {OVERWRITE_FILE}")


def rename():
    s3 = common.client("s3")
    bucket = common.config()["source_bucket"]
    s3.copy_object(Bucket=bucket, Key=PREFIX + RENAMED_FILE,
                   CopySource={"Bucket": bucket, "Key": PREFIX + OVERWRITE_FILE})
    s3.delete_object(Bucket=bucket, Key=PREFIX + OVERWRITE_FILE)
    print(f"renamed: {OVERWRITE_FILE} -> {RENAMED_FILE}")


def compare():
    sql = """SELECT dt, count(*) AS cnt, count(DISTINCT order_id) AS ids, sum(amount) AS total
        FROM {table} GROUP BY dt ORDER BY dt"""
    common.query(sql.format(table=TABLE))
    common.dest_query(sql.format(table=TABLE))


def files():
    common.show_files(TABLE)


def insert():
    common.dest_query(
        f"INSERT INTO {TABLE} VALUES "
        "(999999, 1, 100.0, 'created', TIMESTAMP '2026-11-04 00:00:00', '2026-11-04')"
    )


def complete():
    common.complete_migration(TABLE)
    common.show_table(TABLE)


STEPS = {
    "setup": setup, "start": start, "sync": run_sync, "add": add, "delete": delete,
    "overwrite": overwrite, "rename": rename, "compare": compare, "files": files,
    "list": common.list_migrations, "insert": insert, "complete": complete,
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=STEPS)
    STEPS[parser.parse_args().step]()


if __name__ == "__main__":
    main()
