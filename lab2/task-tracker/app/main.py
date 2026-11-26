"""
Трекер задач для ВКР (ЛР2) — FastAPI + PostgreSQL.
Несколько реплик за nginx: версия и имя реплики в ответах и на странице.
"""

import os
import html
import socket
import logging
from datetime import datetime, timezone
from contextlib import asynccontextmanager

import psycopg
from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("app")

DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql://app:secret@db:5432/taskdb",
)
APP_VERSION = os.environ.get("APP_VERSION", "dev")
HOSTNAME = socket.gethostname()


def _ensure_aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def init_db():
    """Создаёт таблицу tasks. Advisory lock — чтобы реплики не гонялись при старте."""
    log.info("Инициализация базы данных...")
    with psycopg.connect(DATABASE_URL) as conn:
        conn.execute("SELECT pg_advisory_xact_lock(42)")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS tasks (
                id SERIAL PRIMARY KEY,
                title VARCHAR(255) NOT NULL,
                deadline TIMESTAMP,
                comment TEXT,
                is_completed BOOLEAN DEFAULT FALSE,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
    log.info("База данных готова")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="Трекер задач для ВКР",
    description="ЛР2: реплики, nginx, CI/CD",
    version=APP_VERSION,
    lifespan=lifespan,
)


@app.middleware("http")
async def add_replica_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Served-By"] = HOSTNAME
    response.headers["X-App-Version"] = APP_VERSION
    return response


def get_all_tasks():
    with psycopg.connect(DATABASE_URL) as conn:
        return conn.execute(
            """
            SELECT id, title, deadline, comment, is_completed, created_at
            FROM tasks
            ORDER BY created_at DESC
            """
        ).fetchall()


def get_html_page(tasks: list) -> str:
    now = datetime.now(timezone.utc)
    tasks_html = ""
    for task in tasks:
        task_id, title, deadline, comment, is_completed, created_at = task
        css_classes = "task-item"
        if is_completed:
            css_classes += " completed"
        elif _ensure_aware(deadline) and _ensure_aware(deadline) < now:
            css_classes += " overdue"

        safe_title = html.escape(title)
        safe_comment = html.escape(comment) if comment else ""
        deadline_str = deadline.strftime("%d.%m.%Y %H:%M") if deadline else ""
        created_str = created_at.strftime("%d.%m.%Y %H:%M") if created_at else ""
        checked = "checked" if is_completed else ""

        tasks_html += f"""
        <div class="{css_classes}">
            <div class="task-header">
                <form method="POST" action="/tasks/{task_id}/toggle" class="toggle-form">
                    <input type="checkbox" class="task-checkbox" {checked}
                           onchange="this.form.submit()">
                </form>
                <div class="task-content">
                    <span class="task-title">{safe_title}</span>
                    <div class="task-meta">
                        <span class="task-date">Создано: {created_str}</span>
                        {"<span class='task-deadline'>Дедлайн: " + deadline_str + "</span>" if deadline_str else ""}
                    </div>
                    {"<div class='task-comment'>" + safe_comment + "</div>" if safe_comment else ""}
                </div>
                <form method="POST" action="/tasks/{task_id}/delete" class="delete-form">
                    <button type="submit" class="delete-btn" title="Удалить">X</button>
                </form>
            </div>
        </div>
        """

    if not tasks:
        tasks_html = '<div class="empty-state"><p>Задач пока нет.</p></div>'

    total = len(tasks)
    completed = sum(1 for t in tasks if t[4])
    overdue = sum(
        1
        for t in tasks
        if not t[4] and _ensure_aware(t[2]) and _ensure_aware(t[2]) < now
    )

    return f"""<!DOCTYPE html>
<html lang="ru">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Трекер задач для ВКР</title>
    <style>
        * {{ margin: 0; padding: 0; box-sizing: border-box; }}
        body {{
            font-family: Georgia, "Times New Roman", serif;
            background: linear-gradient(160deg, #1a3a4a 0%, #2d5a4a 45%, #c4a35a 100%);
            min-height: 100vh;
            padding: 20px;
        }}
        .container {{ max-width: 800px; margin: 0 auto; }}
        header {{ text-align: center; color: #f5f0e6; margin-bottom: 30px; }}
        header h1 {{ font-size: 2.2em; margin-bottom: 8px; }}
        header p {{ opacity: 0.9; }}
        .stats {{ display: flex; justify-content: center; gap: 16px; margin-bottom: 24px; flex-wrap: wrap; }}
        .stat-badge {{
            background: rgba(245,240,230,0.15);
            padding: 8px 18px; border-radius: 4px; color: #f5f0e6; font-weight: 500;
        }}
        .stat-badge.overdue {{ background: rgba(180,60,50,0.85); }}
        .card {{
            background: #f5f0e6; border-radius: 8px; padding: 28px;
            box-shadow: 0 12px 40px rgba(0,0,0,0.2); margin-bottom: 20px;
        }}
        .card h2 {{ color: #1a3a4a; margin-bottom: 16px; font-size: 1.3em; }}
        .form-group {{ margin-bottom: 14px; }}
        .form-group label {{ display: block; margin-bottom: 4px; color: #3a4a3a; font-size: 0.9em; }}
        .form-group input, .form-group textarea {{
            width: 100%; padding: 10px 14px; border: 2px solid #c4b8a0;
            border-radius: 6px; font-size: 1em; font-family: inherit; background: #fff;
        }}
        .form-group input:focus, .form-group textarea:focus {{
            outline: none; border-color: #2d5a4a;
        }}
        .submit-btn {{
            background: #1a3a4a; color: #f5f0e6; border: none;
            padding: 12px 24px; border-radius: 6px; font-size: 1em;
            font-weight: 600; cursor: pointer; width: 100%; font-family: inherit;
        }}
        .submit-btn:hover {{ background: #2d5a4a; }}
        .task-item {{
            border: 2px solid #d4c8b0; border-radius: 8px; padding: 14px; margin-bottom: 10px;
        }}
        .task-item.completed {{ opacity: 0.65; background: #ebe4d4; }}
        .task-item.completed .task-title {{ text-decoration: line-through; color: #888; }}
        .task-item.overdue {{ border-color: #c45c4a; background: #f8e8e4; }}
        .task-header {{ display: flex; align-items: flex-start; gap: 12px; }}
        .task-checkbox {{ width: 20px; height: 20px; cursor: pointer; accent-color: #2d5a4a; }}
        .task-content {{ flex-grow: 1; }}
        .task-title {{ font-size: 1.05em; font-weight: 600; color: #1a3a4a; display: block; margin-bottom: 4px; }}
        .task-meta {{ display: flex; gap: 12px; flex-wrap: wrap; font-size: 0.85em; color: #5a6a5a; }}
        .task-deadline {{ color: #a03020; font-weight: 500; }}
        .task-comment {{
            margin-top: 6px; padding: 6px 10px; background: #ebe4d4;
            border-radius: 4px; font-size: 0.9em; color: #3a4a3a;
        }}
        .delete-btn {{
            background: none; border: 1px solid #c45c4a; color: #c45c4a;
            cursor: pointer; padding: 2px 8px; border-radius: 4px; font-family: inherit;
        }}
        .empty-state {{ text-align: center; padding: 32px; color: #8a8070; }}
        footer {{
            text-align: center; color: rgba(245,240,230,0.8);
            margin-top: 24px; font-size: 0.9em;
        }}
    </style>
</head>
<body>
    <div class="container">
        <header>
            <h1>Трекер задач для ВКР</h1>
            <p>Управляйте задачами выпускной квалификационной работы</p>
        </header>
        <div class="stats">
            <div class="stat-badge">Всего: {total}</div>
            <div class="stat-badge">Выполнено: {completed}</div>
            {"<div class='stat-badge overdue'>Просрочено: " + str(overdue) + "</div>" if overdue > 0 else ""}
        </div>
        <div class="card">
            <h2>Добавить задачу</h2>
            <form method="POST" action="/tasks">
                <div class="form-group">
                    <label for="title">Название *</label>
                    <input type="text" id="title" name="title" required
                           placeholder="Например: Написать главу 2">
                </div>
                <div class="form-group">
                    <label for="deadline">Дедлайн</label>
                    <input type="datetime-local" id="deadline" name="deadline">
                </div>
                <div class="form-group">
                    <label for="comment">Комментарий</label>
                    <textarea id="comment" name="comment" rows="3"></textarea>
                </div>
                <button type="submit" class="submit-btn">Добавить задачу</button>
            </form>
        </div>
        <div class="card">
            <h2>Список задач</h2>
            {tasks_html}
        </div>
        <footer>
            <p>Версия {APP_VERSION} · ответила реплика {HOSTNAME}</p>
            <p>ЛР2: nginx · реплики · Gitea · CI/CD</p>
        </footer>
    </div>
</body>
</html>"""


@app.get("/", response_class=HTMLResponse)
def index():
    return get_html_page(get_all_tasks())


@app.post("/tasks")
def create_task(
    request: Request,
    title: str = Form(...),
    deadline: str = Form(None),
    comment: str = Form(None),
):
    deadline_value = None
    if deadline:
        try:
            deadline_value = datetime.fromisoformat(deadline)
        except ValueError:
            deadline_value = None

    with psycopg.connect(DATABASE_URL) as conn:
        conn.execute(
            "INSERT INTO tasks (title, deadline, comment) VALUES (%s, %s, %s)",
            (title, deadline_value, comment),
        )
    log.info(
        "Задача от %s: %s",
        request.headers.get("x-real-ip"),
        title,
    )
    return RedirectResponse(url="/", status_code=303)


@app.post("/tasks/{task_id}/toggle")
def toggle_task(task_id: int):
    with psycopg.connect(DATABASE_URL) as conn:
        row = conn.execute(
            "SELECT is_completed FROM tasks WHERE id = %s", (task_id,)
        ).fetchone()
        if row:
            conn.execute(
                "UPDATE tasks SET is_completed = %s WHERE id = %s",
                (not row[0], task_id),
            )
    return RedirectResponse(url="/", status_code=303)


@app.post("/tasks/{task_id}/delete")
def delete_task(task_id: int):
    with psycopg.connect(DATABASE_URL) as conn:
        conn.execute("DELETE FROM tasks WHERE id = %s", (task_id,))
    return RedirectResponse(url="/", status_code=303)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/version")
def version():
    return {"version": APP_VERSION, "host": HOSTNAME}
