# s3tables-hive-iceberg-migration

Amazon S3 Tables の Hive テーブルから Apache Iceberg テーブルへのマネージド移行を検証するコードです。
Zenn の記事で使います。

## 動作確認について

各スクリプトの動作確認は、作者が実機の AWS 環境で手動で実施します。
確認が終わった記事の分から、プルリクエストを作成してマージします。

| スクリプト | 記事の内容 | 動作確認 |
| --- | --- | --- |
| `policy.py` | 不整合ファイルの事前レビューと移行ポリシー | 確認済み |
| `sync.py` | Sync でのファイルの追加・削除・上書きと切り替え | 確認済み |
| `benchmark.py` | 移行前後のクエリ性能とコンパクション | 確認済み |
| `compact.py` | Spark での手動コンパクション | 確認済み |

後片付けの `cleanup.sh` は動作を確認しています。移行中のジョブがある場合のキャンセルは、確認していません。
`benchmark.py small-sync` を途中で失敗した状態から再実行する場合の動きは、確認していません。

AWS の利用料金がかかります。検証が終わったら「後片付け」を実行してください。

## 必要なもの

- AWS CLI v2（`aws login` が使えるバージョン）
- Terraform 1.11 以上
- Python 3.12 以上
- S3 Tables と AWS 分析サービスの統合（`s3tablescatalog`）の有効化

分析サービスとの統合はアカウントとリージョン単位の設定のため、Terraform では管理せず、後片付けでも削除しません。
有効になっていない場合は、[公式ドキュメントの AWS CLI の手順](https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-tables-integrating-aws.html#integrate-cli)で `s3tablescatalog` カタログを作成します。
`aws glue get-catalog --catalog-id s3tablescatalog` で確認できます。
Lake Formation で権限を管理している場合は、移行先テーブルを参照する権限も必要です。

移行 API は boto3 から呼び出すため、AWS CLI の移行コマンドは使いません。

## セットアップ

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

aws login

terraform -chdir=terraform init
(eval "$(aws configure export-credentials --format env)" && terraform -chdir=terraform apply)
```

`aws login` の認証情報は短時間で更新されます。環境変数に書き出した値は更新されないため、Terraform を実行するときだけ、かっこで囲んだサブシェル内で書き出します。
Python スクリプトは boto3 が認証情報を読み込んで更新するので、書き出しは不要です。ログインの有効期限が切れたら、`aws login` をもう一度実行します。
リージョンのデフォルトは `ap-northeast-1` です。

実行結果と移行レポートは `results/` に保存します。アカウント ID を含むため、Git では管理しません。

## 1. 不整合ファイルと移行ポリシー

```bash
python3 policy.py setup
python3 policy.py review                 # 事前レビュー（pendingReview で停止するか、計画段階で失敗する）
python3 policy.py relaxed                # drop / setNull で移行する

# 事前レビューのサンプルに使われるファイルを変えて、もう一度確認する
python3 policy.py touch-normal
python3 policy.py review --table orders_dirty_fail_2
python3 policy.py approve <migrationId>  # pendingReview で停止した場合のみ
```

### 列を追加したファイルがサンプルの場合

環境を作り直した直後に実行します。

```bash
python3 policy.py setup
python3 policy.py touch-extra
python3 policy.py review --table orders_dirty_fail_extra
```

サンプルに使われたファイルは、テーブル互換性レポートの `schemaInference.sample` の行で確認します。

```bash
grep -E 'schemaInference.sample|schemaValidation.sample|invalid' \
  results/reports/<migrationId>/table-compatibility-report/v1/report.csv
```

## 2. Sync

上から順に実行します。`complete` は取り消せません。
`compare` と `files` は、確認したいタイミングで実行します。

```bash
python3 sync.py setup
python3 sync.py start
python3 sync.py compare

# 追加
python3 sync.py add
python3 sync.py sync
python3 sync.py compare

# 削除
python3 sync.py files
python3 sync.py delete
python3 sync.py sync
python3 sync.py files
python3 sync.py compare

# 上書きと復旧
python3 sync.py overwrite
python3 sync.py sync
python3 sync.py list
python3 sync.py sync       # 何も直さずに再実行する
python3 sync.py rename
python3 sync.py sync
python3 sync.py compare

# 切り替え
python3 sync.py insert     # Complete 前は失敗する
python3 sync.py complete
python3 sync.py insert     # Complete 後
python3 sync.py sync       # Complete 後はエラーになる
```

## 3. クエリ性能とコンパクション

デフォルトでは 600 ファイル、1,200 万行（約 290 MiB）を生成します。

```bash
# 移行前
python3 benchmark.py setup
python3 benchmark.py bench t1_hive --source hive

# 移行直後
python3 benchmark.py start
python3 benchmark.py files
python3 benchmark.py bench t2_migrated --source dest
python3 benchmark.py bench-pair            # 移行元と移行先を交互に計測する

# 小さいファイルを追加する Sync を10回実行して、切り替える
python3 benchmark.py small-sync            # 30分以上かかる
python3 benchmark.py files
python3 benchmark.py snapshots
python3 benchmark.py complete
python3 benchmark.py bench t3_before_compaction --source dest --runs 15

# 自動コンパクションの状態を確認する（実行のタイミングは指定できない）
python3 benchmark.py maintenance
python3 benchmark.py files
python3 benchmark.py snapshots
```

作者の確認では、状態が `Successful` になっても、追加した小さいファイルはまとめられませんでした。
状態だけでなく、`files` と `snapshots` で確認してください。

計測値は `results/bench.csv` に追記します。`bench-stats` は、計測済みのクエリの時間の内訳を表示します。
後片付けの前に実行してください。

```bash
python3 benchmark.py bench-stats
```

### 手動コンパクション

Athena の `OPTIMIZE` は S3 Tables では使えないため、手元の PC で Spark の `rewrite_data_files` を実行します。
`dt=2026-11-04` のパーティションが対象です。Java は `jdk4py` でインストールします。
次の例は [uv](https://docs.astral.sh/uv/) で Python 3.11 の仮想環境を作ります。

```bash
uv venv --python 3.11 .venv-spark
uv pip install --python .venv-spark/bin/python -r requirements-compact.txt

(eval "$(aws configure export-credentials --format env)" && AWS_REGION=ap-northeast-1 .venv-spark/bin/python -u compact.py)

python3 benchmark.py files
python3 benchmark.py snapshots
python3 benchmark.py bench t5_manual_compaction --source dest --runs 15
```

初回は Maven から依存パッケージをダウンロードします。

## 後片付け

仮想環境を有効にした状態で実行します。

```bash
./cleanup.sh
```

最初に一度だけ確認を求めます。`yes` を入力すると、移行中のジョブのキャンセル、移行先テーブルの削除、`terraform destroy` を順に実行します。
バケット内のオブジェクトと Athena のクエリ結果も削除されます。
