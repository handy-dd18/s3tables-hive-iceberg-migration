import random
from datetime import datetime, timedelta

import pyarrow as pa
import pyarrow.parquet as pq

STATUSES = ["created", "paid", "shipped", "cancelled"]
SCHEMA = pa.schema([
    ("order_id", pa.int64()),
    ("customer_id", pa.int32()),
    ("amount", pa.float64()),
    ("status", pa.string()),
    ("ordered_at", pa.timestamp("us")),
])


def make_rows(start_id, n, dt):
    base = datetime.strptime(dt, "%Y-%m-%d")
    return {
        "order_id": list(range(start_id, start_id + n)),
        "customer_id": [random.randint(1, 10000) for _ in range(n)],
        "amount": [round(random.uniform(100, 50000), 2) for _ in range(n)],
        "status": [random.choice(STATUSES) for _ in range(n)],
        "ordered_at": [base + timedelta(seconds=random.randint(0, 86399)) for _ in range(n)],
    }


def write(path, rows, schema=SCHEMA):
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.table(rows, schema=schema), path, compression="snappy")
