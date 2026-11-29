"""移行ジョブが作成したテーブルを削除する（cleanup.sh から実行する）"""
import time

import common


def list_all(s3tables, bucket_arn):
    params, migrations = {"tableBucketARN": bucket_arn}, []
    while True:
        res = s3tables.list_table_migrations(**params)
        migrations += res["migrations"]
        if not res.get("nextToken"):
            return migrations
        params["nextToken"] = res["nextToken"]


def main():
    s3tables = common.client("s3tables")
    bucket_arn = common.config()["table_bucket_arn"]

    migrations = list_all(s3tables, bucket_arn)
    for m in migrations:
        if m["state"] in ("new", "planning", "pendingReview", "queued", "migrating"):
            s3tables.update_table_migration(migrationId=m["migrationId"], requestedState="cancelled")
            print(f"cancel: {m['name']} {m['migrationId']}")
            while s3tables.get_table_migration(migrationId=m["migrationId"])["state"] not in common.FINISHED:
                time.sleep(10)

    tables = [
        t for page in s3tables.get_paginator("list_tables").paginate(tableBucketARN=bucket_arn)
        for t in page["tables"]
    ]
    for t in tables:
        s3tables.delete_table(tableBucketARN=bucket_arn, namespace=t["namespace"][0], name=t["name"])
        print(f"delete table: {t['name']}")


if __name__ == "__main__":
    main()
