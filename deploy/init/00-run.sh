#!/bin/sh
# 容器首次启动时按顺序灌库。
# 由 postgres 官方镜像的 entrypoint source 执行（Windows 挂载通常没有执行位，
# 会被当作 .sh 直接 source，所以只用 POSIX sh 语法、不依赖自身路径）。
set -e

echo "[init] loading schema and seed ..."

for f in /db/schema.sql /db/seed/*.sql; do
    [ -f "$f" ] || continue
    echo "[init] -> $f"
    psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" -f "$f"
done

echo "[init] done"
