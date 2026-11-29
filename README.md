# s3tables-hive-iceberg-migration

Amazon S3 Tables の Hive テーブルから Apache Iceberg テーブルへのマネージド移行を検証するコードです。
Zenn の記事で使います。

## 動作確認について

各スクリプトの動作確認は、作者が実機の AWS 環境で手動で実施します。
確認が終わった記事の分から、プルリクエストを作成してマージします。
未確認の記事のスクリプトは、確認後に追加します。

| スクリプト | 記事の内容 | 動作確認 |
| --- | --- | --- |
| `policy.py` | 不整合ファイルの事前レビューと移行ポリシー | 確認済み |
| `sync.py` | Sync でのファイルの追加・削除・上書きと切り替え | 未実施 |
| `benchmark.py` | 移行前後のクエリ性能とコンパクション | 未実施 |

`cleanup.sh` と `delete_tables.py` は、まだ動作を確認していません。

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

## 後片付け

仮想環境を有効にした状態で実行します。

```bash
./cleanup.sh
```

最初に一度だけ確認を求めます。`yes` を入力すると、移行中のジョブのキャンセル、移行先テーブルの削除、`terraform destroy` を順に実行します。
バケット内のオブジェクトと Athena のクエリ結果も削除されます。
