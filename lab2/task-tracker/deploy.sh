#!/bin/sh
# Выкладка новой версии без простоя (rolling update):
# новые реплики поднимаются рядом со старыми, старые убираются
# только после того, как новые прошли проверку здоровья.
set -eu
: "${APP_IMAGE:?Укажите образ: APP_IMAGE=... ./deploy.sh}"
export APP_IMAGE
REPLICAS=3
TIMEOUT=60
OLD=$(docker compose ps -q app)
echo "==> Разворачиваю $APP_IMAGE"
if [ -z "$OLD" ]; then
  docker compose up -d
  exit 0
fi
# 1. Запускаем столько же новых реплик рядом со старыми
docker compose up -d --no-deps --no-recreate --scale app=$((REPLICAS * 2)) app
NEW=$(docker compose ps -q app | grep -v -F "$OLD" || true)
# 2. Ждём, пока каждая новая реплика станет healthy
for c in $NEW; do
  t=0
  until [ "$(docker inspect -f '{{.State.Health.Status}}' "$c")" = healthy ]; do
    t=$((t + 1))
    if [ $t -gt $TIMEOUT ]; then
      echo "!!! Реплика $(echo $c | cut -c1-12) не поднялась — откат"
      echo "!!! Старая версия продолжает работать"
      docker rm -f $NEW >/dev/null
      exit 1
    fi
    sleep 1
  done
  echo " новая реплика $(echo $c | cut -c1-12) готова"
done
# 3. Останавливаем старые реплики по одной
for c in $OLD; do
  docker stop "$c" >/dev/null && docker rm "$c" >/dev/null
  echo " старая реплика $(echo $c | cut -c1-12) остановлена"
  sleep 2
done
echo "==> Готово: работает $APP_IMAGE"
