# ЛР2: инструкция для Ubuntu в VirtualBox

Пакет `lab2/` готовится на другом компьютере. **Всю практику ниже выполняйте внутри Ubuntu VM**, где стоят Docker, git и curl.

Гостевая книга из методички — только пример. Здесь приложение — **трекер задач** (`task-tracker`).

---

## 0. Перенос файлов на ВМ

На хосте с VirtualBox скопируйте содержимое папки `lab2/`:

```text
lab2/task-tracker  →  ~/task-tracker
lab2/infra         →  ~/infra
```

Примеры:

```bash
# Shared Folder VirtualBox (путь подставьте свой)
cp -r /media/sf_lab2/task-tracker ~/task-tracker
cp -r /media/sf_lab2/infra ~/infra

# или scp с Windows/другого хоста
# scp -r lab2/task-tracker user@<IP-ВМ>:~/task-tracker
```

### Сеть VirtualBox

- **Bridged Adapter** — удобно открывать с хоста `http://<IP-ВМ>/` и `http://<IP-ВМ>:3000`
- или **NAT** + проброс портов гостя `80→80`, `3000→3000`

Узнать IP ВМ: `ip a` или `hostname -I`.

### Требования

- ОЗУ ≥ 2 ГБ, свободно на диске ≥ 10 ГБ
- Docker Engine + Compose v2, git, curl
- Свободны порты **80** и **3000**

Проверка:

```bash
docker --version
docker compose version
git --version
curl --version
```

Если Docker Hub недоступен:

```bash
sudo tee /etc/docker/daemon.json <<'EOF'
{"registry-mirrors": ["https://mirror.gcr.io"]}
EOF
sudo systemctl restart docker
```

Если остался стек ЛР1 (Prometheus/Grafana) — **остановите** (вместе с Gitea в 2 ГБ не влезет):

```bash
cd ~/lab && docker compose down   # путь к ЛР1, если он есть
```

---

## Часть 1. Обратный прокси и балансировка

### 1.1. Первый запуск (простая nginx-конфигурация)

Для шагов про scale без `resolve` временно подставьте простую conf:

```bash
cd ~/task-tracker
cp nginx/default.conf nginx/default.conf.final
cp nginx/default.conf.simple nginx/default.conf

docker compose up -d --build
docker compose ps
```

Ожидание: nginx, **три** контейнера `app` в `healthy`, `db` healthy.

### 1.2. Браузер

Откройте `http://localhost` или `http://<IP-ВМ>`.

Несколько раз обновите страницу. **Внизу** меняются «ответила реплика …» — round-robin между репликами.

### 1.3. Сколько запросов у каждой реплики

```bash
for i in $(seq 12); do
  curl -s -o /dev/null -D - http://localhost/health | grep -i x-served-by
done | sort | uniq -c
```

### 1.4. Заголовки и лог клиента

```bash
curl -si http://localhost/ | head -20
curl -si -X POST --data-urlencode 'title=привет из curl' http://localhost/tasks
docker compose logs app | grep Задача
```

- `Server` — nginx
- `X-Upstream` — адрес реплики, куда ушёл запрос
- в логе app — IP из `X-Real-IP` (настоящий клиент, не адрес nginx)

### 1.5. Сегментация сетей

```bash
docker compose exec nginx getent hosts db || true
docker compose exec app getent hosts db

for s in app db; do
  docker compose exec $s bash -c \
    'timeout 3 bash -c "echo > /dev/tcp/pypi.org/443" 2>/dev/null \
     && echo "$HOSTNAME: есть выход" || echo "$HOSTNAME: нет выхода"'
done
```

Ожидание: nginx **не** резолвит `db`; app резолвит; у `db` (сеть `internal`) выхода в интернет нет.

### 1.6. Scale до 5 без динамического DNS

```bash
docker compose up -d --scale app=5
for i in $(seq 20); do
  curl -s -o /dev/null -D - http://localhost/health | grep -i x-served-by
done | sort | uniq -c
```

С простой conf nginx запомнил старые IP — новых реплик в выдаче может не быть (или не все 5).

### 1.7. Итоговая conf с `resolve`

```bash
cp nginx/default.conf.final nginx/default.conf
docker compose exec nginx nginx -t
docker compose exec nginx nginx -s reload

docker compose up -d --scale app=5
for i in $(seq 20); do
  curl -s -o /dev/null -D - http://localhost/health | grep -i x-served-by
done | sort | uniq -c
```

Теперь должны отвечать **все пять** реплик.

> В итоговой conf уже есть `limit_req` (доп. задание). Если 429 мешает экспериментам части 1 — временно закомментируйте `limit_req` / `limit_req_status`, сделайте `nginx -s reload`, потом верните.

### 1.8. Отказ реплики

```bash
docker kill tasktracker-app-2
for i in $(seq 20); do curl -s -o /dev/null -w '%{http_code} ' http://localhost/health; done; echo
docker compose logs nginx | grep -E 'error|warn' | tail -20
docker compose ps
```

Compose с `restart: unless-stopped` поднимет реплику снова. Клиент обычно без ошибок за счёт `proxy_next_upstream`.

### 1.9. least_conn и возврат к 3 репликам

В `nginx/default.conf` раскомментируйте `# least_conn;`, затем:

```bash
docker compose exec nginx nginx -t && docker compose exec nginx nginx -s reload
# снова uniq -c по X-Served-By
docker compose up -d --scale app=3
```

При коротких одинаковых запросах распределение почти как round-robin; разница заметна при долгих/разных по длительности соединениях.

### 1.10. Rate limit → 429 (доп. задание)

Убедитесь, что в conf включены `limit_req` и `limit_req_status 429`, reload, затем:

```bash
for i in $(seq 40); do curl -s -o /dev/null -w '%{http_code}\n' http://localhost/health; done | sort | uniq -c
```

Должны появиться коды **429**.

---

## Часть 2. Gitea и реестр образов

### 2.1. Запуск Gitea

```bash
cd ~/infra
docker compose up -d
```

Откройте http://localhost:3000 (или `http://<IP-ВМ>:3000`).

### 2.2. Администратор

```bash
docker compose exec -u git gitea gitea admin user create --admin \
  --username student --password 'Student123!' \
  --email student@example.com --must-change-password=false
```

Войдите в веб-интерфейс: `student` / `Student123!`.

### 2.3. Репозиторий

«+» → «Новый репозиторий» → имя **`task-tracker`**.  
Флажок «Инициализировать репозиторий» **не** ставьте.

### 2.4. Токен

Аватар → Настройки → Приложения → токен `registry`, права package и repository — чтение и запись.

```bash
export TOKEN=<скопированный_токен>

# или из CLI:
export TOKEN=$(docker compose exec -T -u git gitea gitea admin user \
  generate-access-token --username student --token-name registry \
  --scopes write:package,write:repository --raw)
echo "$TOKEN"
```

### 2.5. Push кода

```bash
cd ~/task-tracker
chmod +x deploy.sh
git init -b main
git add .
git commit -m "Трекер задач: nginx + 3 реплики"
git remote add origin http://localhost:3000/student/task-tracker.git
git push -u origin main
# логин: student, пароль: токен (не Student123!)
```

В браузере проверьте файлы репозитория.

### 2.6. Публикация образа

```bash
cd ~/task-tracker
echo "$TOKEN" | docker login localhost:3000 -u student --password-stdin
TAG=$(git rev-parse --short HEAD)
docker tag task-tracker:local localhost:3000/student/task-tracker:$TAG
docker tag task-tracker:local localhost:3000/student/task-tracker:1.0.0
docker push localhost:3000/student/task-tracker:$TAG
docker push localhost:3000/student/task-tracker:1.0.0
```

Второй push часто пишет `Layer already exists`; digest у двух тегов совпадает.

Пакеты: профиль → «Пакеты». API:

```bash
curl -s -u student:$TOKEN http://localhost:3000/v2/student/task-tracker/tags/list
```

### 2.7. Запуск из реестра

```bash
docker rmi localhost:3000/student/task-tracker:1.0.0 || true
export APP_IMAGE=localhost:3000/student/task-tracker:1.0.0
docker compose pull app
docker compose up -d
docker compose ps app --format '{{.Name}} {{.Image}}'
unset APP_IMAGE
```

---

## Часть 3. CI/CD

### 3.1. Локальные тесты

```bash
cd ~/task-tracker
docker build --target test app
```

### 3.2. Rolling deploy vs «наивный» up

Терминал 2 (нагрузка ~30 с):

```bash
for i in $(seq 3000); do
  curl -s -o /dev/null -w '%{http_code}\n' -m 5 http://localhost/
done | sort | uniq -c
```

Терминал 1 (во время нагрузки):

```bash
docker build --build-arg APP_VERSION=manual \
  -t localhost:3000/student/task-tracker:manual app
APP_IMAGE=localhost:3000/student/task-tracker:manual ./deploy.sh
curl -s http://localhost/version
```

Сравните с наивным обновлением (снова под нагрузкой):

```bash
APP_IMAGE=localhost:3000/student/task-tracker:1.0.0 docker compose up -d
```

У `deploy.sh` ошибок 502 почти нет; у обычного `up -d` их больше (все старые реплики гасятся сразу).

### 3.3. Раннер

```bash
cd ~/infra
echo "RUNNER_TOKEN=$(docker compose exec -T -u git gitea \
  gitea actions generate-runner-token)" > .env
# уберите лишние пробелы/переносы в .env при необходимости
docker compose --profile ci up -d
docker compose logs runner
```

Проверка: http://localhost:3000/-/admin/actions/runners — виден `vm-runner`.

### 3.4. Секрет

В репозитории `task-tracker`: Настройки → Действия → Секреты →  
`REGISTRY_TOKEN` = значение `$TOKEN` из части 2.

### 3.5. Первый пайплайн

Файлы CI уже в проекте. Если ещё не запушены после правок:

```bash
cd ~/task-tracker
git add .
git commit -m "CI/CD: тесты, сборка, выкладка, Trivy, rollback"
git push
```

Вкладка «Действия»: jobs **build** и **deploy**. Во время deploy можно снова гонять нагрузку.

```bash
curl -s http://localhost/version
curl -s -u student:$TOKEN http://localhost:3000/v2/student/task-tracker/tags/list
```

### 3.6. Автообновление сайта

Измените заголовок в `app/main.py` (текст в `<h1>`), commit + push.  
После зелёного пайплайна сайт обновится; `/version` совпадёт с коротким хешем (`git log --oneline -1`).

### 3.7. Сломанный тест

Временно в `/health` верните `{"status": "fail"}`, push.  
Пайплайн упадёт на шаге «Тесты», версия на сайте **не** сменится.

```bash
git revert --no-edit HEAD
git push
```

---

## Дополнительное задание (45+)

### A. Откат по тегу

Вручную:

```bash
cd ~/task-tracker
APP_IMAGE=localhost:3000/student/task-tracker:1.0.0 ./deploy.sh
curl -s http://localhost/version
```

Через Gitea: Actions → workflow **Rollback** → Run → ввод `tag` (например `1.0.0`).

### B. Нерабочая версия и откат deploy.sh

Чёткая последовательность для защиты:

1. Убедитесь, что сейчас 3 healthy реплики рабочей версии (`docker compose ps`).
2. В `docker-compose.yml` у `app.environment` временно поставьте  
   `DATABASE_URL: postgresql://app:WRONG@db:5432/taskdb`.
3. Соберите и выложите «плохой» образ:

```bash
cd ~/task-tracker
docker build --build-arg APP_VERSION=bad -t localhost:3000/student/task-tracker:bad app
APP_IMAGE=localhost:3000/student/task-tracker:bad ./deploy.sh
```

4. Скрипт должен написать про откат и удалить новые реплики.  
   `curl -s http://localhost/health` и `docker compose ps` — **старая** версия жива.
5. **Обязательно верните** правильный пароль `secret` в `docker-compose.yml`.
6. В отчёте: единичные 502 возможны — DNS Docker отдаёт IP новых реплик до healthcheck, nginx может кратковременно попасть на них.

### C. Разделение CI и CD / только тесты на PR

В `ci.yml` уже: job `build` + `deploy` с `needs: build`; deploy только на `push` в `main`.

Проверка:

1. Создайте ветку, измените файл, push.
2. В Gitea: New Pull Request → main.
3. В Actions для PR выполняется **build** (тесты/сборка/Trivy), **deploy нет**.

### D. Rate limit 429

См. п. 1.10.

### E. Trivy

В логе job `build` шаг «Сканирование Trivy».  
`--exit-code 1 --severity CRITICAL` — при CRITICAL push не выполняется (шаг публикации после сканера и только на main).

Первый запуск Trivy качает БД уязвимостей — нужен интернет, подождите.

---

## Краткие ответы на контрольные вопросы

1. **Reverse vs forward proxy.** Forward — клиент ходит в интернет через прокси. Reverse — снаружи один вход к внутренним сервисам (TLS, сжатие, балансировка, единая точка).
2. **Порт только у nginx.** Один host-порт нельзя повесить на три контейнера app сразу.
3. **Масштабирование.** Нужен shared state (БД). In-memory список в процессе — у каждой реплики свой.
4. **DNS Docker.** Имя `app` → несколько A-записей. Без `resolve` nginx резолвит один раз при старте; `resolver`+`zone`+`resolve` — периодический переспрос.
5. **Балансировка.** round-robin по кругу; least_conn — меньше активных соединений; ip_hash — липкость сессии, при scale часть клиентов «прилипает» к упавшей/новой неравномерно.
6. **X-Real-IP / X-Forwarded-For.** Иначе app видит IP nginx. Не доверять заголовкам с интернета без своего прокси.
7. **backend internal.** Принцип наименьших привилегий: БД без интернета, nginx без доступа к БД.
8. **docker kill.** `proxy_next_upstream` + restart политики Compose — клиент почти не видит сбой.
9. **Имя образа.** `registry/owner/name:tag`. Tag плавающий; digest — содержимое. `latest` ненадёжен для prod.
10. **Layer already exists.** Реестр хранит слои; повторно те же слои не грузятся.
11. **Токен.** Можно отозвать без смены пароля; минимальные права package+repository.
12. **HTTP localhost.** Docker доверяет loopback без TLS; с другой машины нужен HTTPS или insecure-registries.
13. **Путь:** push → Gitea → runner → контейнер задачи → test/build/Trivy/push в registry → deploy.sh → новые реплики → nginx по DNS.
14. **Тесты в stage.** То же окружение, что prod; pytest не попадает в prod-образ.
15. **Наивный up.** Гасит все реплики сразу → 502. `deploy.sh`: `--no-recreate --scale --no-deps`, потом stop старых.
16. **Плохой healthcheck.** Скрипт откатывает новые; редкие 502 — DNS отдаёт IP до ready. В k8s — readinessProbe.
17. **docker.sock.** Фактически root на хосте. На общих CI — rootless, DinD, Kaniko.
18. **Секреты.** В Gitea encrypted → `${{ secrets.* }}`, маскируются в логах; в YAML не хранить.

---

## Чеклист сдачи

- [ ] 3 (и scale 5) реплики за nginx, футер с hostname
- [ ] Сети frontend/backend, 429
- [ ] Gitea + образ в пакетах + tags/list
- [ ] deploy.sh без простоя vs наивный up
- [ ] Actions: build → deploy на main; PR без deploy
- [ ] Trivy в пайплайне
- [ ] Rollback (ручной и/или workflow)
- [ ] Bad deploy с откатом скрипта
- [ ] Сломанный тест не выкатывает версию
