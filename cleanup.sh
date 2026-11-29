#!/usr/bin/env bash
# 検証で作成した AWS リソースをまとめて削除する
set -euo pipefail
cd "$(dirname "$0")"

read -rp "移行先テーブルを含む検証用リソースをすべて削除します。続行する場合は yes を入力してください: " answer
[[ $answer == yes ]] || exit 1

python3 delete_tables.py

# Terraform を実行する直前に認証情報を書き出す
creds=$(aws configure export-credentials --format env)
eval "$creds"
terraform -chdir=terraform destroy -auto-approve
