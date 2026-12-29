"""Populate or verify a TaskFlow demonstration through the public web REST API."""

import argparse
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date, timedelta
from getpass import getpass
from hashlib import sha256
from http.client import HTTPException
from http.cookiejar import CookieJar
import json
import os
from pathlib import Path
import re
import sys
from tempfile import gettempdir
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit, urlunsplit
from urllib.request import HTTPCookieProcessor, HTTPRedirectHandler, ProxyHandler, Request, build_opener

from demo_catalog import BOARDS, INBOX, THEMES, USERS


class SeedError(Exception):
    pass


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class Api:
    def __init__(self, origin, timeout):
        self.origin = origin
        self.timeout = timeout
        self.opener = build_opener(ProxyHandler({}), NoRedirects(), HTTPCookieProcessor(CookieJar()))

    def request(self, method, path, body=None, *, expected=200, conflict=None):
        headers = {"Accept": "application/json"}
        if method != "GET":
            headers.update({"Origin": self.origin, "X-Requested-With": "XMLHttpRequest"})
        data = None
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        label = f"{method} {path.split('?', 1)[0]}"
        try:
            with self.opener.open(Request(f"{self.origin}/api/v1{path}", data, headers, method=method),
                                  timeout=self.timeout) as response:
                if response.status != expected:
                    raise SeedError(f"{label}: неожиданный HTTP {response.status}.")
                return json.load(response)
        except HTTPError as error:
            with error:
                try:
                    code = json.load(error).get("code", "")
                except (ValueError, AttributeError, OSError, HTTPException):
                    code = ""
                if error.code == 409 and conflict and code == conflict:
                    return None
                if error.code < 500:
                    safe_code = f" ({code})" if isinstance(code, str) and re.fullmatch(r"[a-z_]{1,60}", code) else ""
                    raise SeedError(f"{label}: HTTP {error.code}{safe_code}.") from None
        except (URLError, OSError, HTTPException, ValueError):
            pass
        if method == "GET":
            raise SeedError(f"{label}: не удалось получить данные. Проверьте соединение и запустите скрипт снова.")
        raise SeedError(f"{label}: результат операции не подтверждён. Запрос не повторён. "
                        "Дождитесь завершения работы сервера и запустите скрипт заново для сверки данных.")

    def get(self, path):
        return self.request("GET", path)

    def post(self, path, body, *, expected=201, conflict=None):
        return self.request("POST", path, body, expected=expected, conflict=conflict)


@dataclass(frozen=True)
class TaskSpec:
    ref: str
    author: str
    title: str
    description: str | None
    difficulty: int
    assignee: str | None = None
    targets: tuple[tuple[str, str], ...] = ()


def catalogue():
    specs = {board.key: board for board in BOARDS}
    for letter, board, topics, actions, detail in THEMES:
        spec = specs[board]
        team = (spec.owner, *spec.members)
        for i, topic in enumerate(topics):
            for j, verb in enumerate(actions):
                number = i * len(actions) + j + 1
                author = team[(i + j) % len(team)]
                assignee = team[(i + j + 1) % len(team)] if spec.members and number % 4 else None
                primary = (board, spec.columns[(i + j) % len(spec.columns)])
                secondary = ()
                if board == "product" and number <= 40:
                    # All 40 authors must be on both boards. Keep positions independent.
                    author = ("marina", "alex")[j % 2]
                    secondary = (("roadmap", specs["roadmap"].columns[(i + 2 * j + 1) % 3]),)
                yield TaskSpec(f"{letter}{number:03}", author, f"{verb} · {topic}",
                               None if number % 5 == 0 else f"Контекст: {topic}. {detail}",
                               number, assignee, (primary, *secondary))
    for index, author in enumerate(USERS):
        for number, action in enumerate(INBOX, 1):
            topic = THEMES[index][2][(number - 1) % len(THEMES[index][2])]
            yield TaskSpec(f"I{index + 1}{number:02}", author, f"{action} · {topic}",
                           None if number % 3 == 0 else f"Заметка по теме «{topic}». Уточнить на неделе.", number)


@dataclass
class Seed:
    origin: str
    namespace: str
    timeout: float
    reference_date: date
    verify_only: bool
    sessions: dict = field(default_factory=dict)
    users: dict = field(default_factory=dict)
    boards: dict = field(default_factory=dict)
    columns: dict = field(default_factory=dict)
    created: dict = field(default_factory=lambda: dict.fromkeys(("users", "boards", "members", "columns", "tasks", "placements"), 0))

    def accounts(self, password):
        for person in USERS:
            api = Api(self.origin, self.timeout)
            body = {"email": f"demo-{self.namespace}-{person}@example.com", "password": password}
            if not self.verify_only:
                user = api.post("/auth/register", body, conflict="email_already_registered")
                self.created["users"] += user is not None
            user = api.post("/auth/login", body, expected=200)
            self.sessions[person] = api
            self.users[person] = user
        print(f"Аккаунты проверены: {len(self.users)}.", flush=True)

    def structure(self):
        owned = {user: api.get("/boards") for user, api in self.sessions.items()}
        member_count = 0
        for spec in BOARDS:
            api = self.sessions[spec.owner]
            name = f"{spec.name} · демо {self.namespace}"
            board = distinct((item for item in owned[spec.owner] if item["name"] == name), name)
            kind = "shared" if spec.members else "personal"
            if not board:
                self.missing(name)
                board = api.post("/boards", {"name": name, "type": kind})
                self.created["boards"] += 1
            if board["role"] != "owner" or board["type"] != kind:
                raise SeedError(f"Доска «{name}» имеет другого владельца или тип. Изменений в неё не внесено.")
            board_id = board["id"]
            self.boards[spec.key] = board_id
            if spec.members:
                current = {user["id"] for user in api.get(f"/boards/{board_id}/members")["members"]}
                for person in spec.members:
                    if self.users[person]["id"] not in current:
                        self.missing(f"участник «{name}»")
                        api.post(f"/boards/{board_id}/members", {"email": self.users[person]["email"]})
                        self.created["members"] += 1
                    member_count += 1
            columns = api.get(f"/boards/{board_id}")["columns"]
            for name in spec.columns:
                column = distinct((item for item in columns if item["name"] == name), f"{spec.name} / {name}")
                if not column:
                    self.missing(f"колонка «{name}»")
                    column = api.post(f"/boards/{board_id}/columns", {"name": name})
                    self.created["columns"] += 1
                self.columns[spec.key, name] = column["id"]
        print(f"Доски: {len(self.boards)}; колонки: {len(self.columns)}; членства: {member_count}.", flush=True)
        return member_count

    def missing(self, item):
        if self.verify_only:
            raise SeedError(f"Не найден демонстрационный объект: {item}.")

    def inventory(self):
        marker = re.compile(r"\[" + re.escape(self.namespace) + r"-([PMTLI][0-9]{3})\]")
        tasks = {}
        for api in self.sessions.values():
            offset = 0
            while True:
                query = urlencode({"q": f"[{self.namespace}-", "limit": 100, "offset": offset})
                page = api.get(f"/tasks?{query}")
                for item in page["items"]:
                    match = marker.search(item["title"])
                    if not match:
                        continue
                    ref = match[1]
                    if ref not in tasks:
                        tasks[ref] = item
                    elif tasks[ref]["id"] != item["id"]:
                        raise SeedError(f"Метка {ref} принадлежит двум задачам. Проверьте их вручную.")
                    else:
                        combined = {placement["id"]: placement for placement in tasks[ref]["placements"]}
                        combined.update((placement["id"], placement) for placement in item["placements"])
                        tasks[ref]["placements"] = list(combined.values())
                if not page["has_more"]:
                    break
                offset += 100
        return tasks

    def populate(self, plans):
        existing = self.inventory()
        for index, plan in enumerate(plans, 1):
            api = self.sessions[plan.author]
            task = existing.get(plan.ref)
            targets = [{"board_id": self.boards[board], "column_id": self.columns[board, column]}
                       for board, column in plan.targets]
            if not task:
                self.missing(plan.ref)
                body = {"title": f"{plan.title} [{self.namespace}-{plan.ref}]"}
                if plan.description:
                    body["description"] = plan.description
                if plan.difficulty % 6:
                    body["priority"] = ("low", "medium", "high")[plan.difficulty % 3]
                if plan.difficulty % 4:
                    body["due_date"] = (self.reference_date + timedelta(days=plan.difficulty % 39 - 9)).isoformat()
                if targets:
                    body.update(targets[0])
                if plan.assignee:
                    body["assignee_id"] = self.users[plan.assignee]["id"]
                task = api.post("/tasks", body)
                self.created["tasks"] += 1
                self.created["placements"] += bool(targets)
            present = {item["board_id"] for item in task["placements"]}
            # Respect later moves and the redistribution of inbox items. Restore only
            # missing secondary placements on otherwise intact showcase tasks.
            if targets and targets[0]["board_id"] in present:
                for target in targets[1:]:
                    if target["board_id"] not in present:
                        self.missing(f"дополнительное размещение {plan.ref}")
                        api.post(f"/tasks/{task['id']}/placements", target)
                        self.created["placements"] += 1
            if index % 50 == 0:
                print(f"Обработано задач: {index}/{len(plans)} (новых: {self.created['tasks']}).", flush=True)

    def verify(self, plans, member_count):
        inventory = self.inventory()
        tasks = [inventory[plan.ref] for plan in plans if plan.ref in inventory]
        task_ids = {task["id"] for task in tasks}
        placements = {item["id"] for task in tasks for item in task["placements"]}
        distributed = sum(bool(task["placements"]) for task in tasks)
        inbox = sum(task["is_inbox"] for task in tasks)
        multiple = sum(len(task["placements"]) > 1 for task in tasks)
        if len(task_ids) != len(plans) or distributed < 500 or not inbox or not multiple:
            raise SeedError("Демонстрационный набор неполон. Проверьте, не были ли переименованы или удалены его объекты.")
        print(f"Через REST подтверждено: пользователей {len(self.users)}, досок {len(self.boards)}, "
              f"колонок {len(self.columns)}, членств {member_count}, уникальных задач {len(task_ids)}, "
              f"размещений {len(placements)}. На досках {distributed}, во входящих {inbox}, на нескольких досках {multiple}.")
        print("Создано за запуск (аккаунты / доски / членства / колонки / задачи / размещения): "
              + " / ".join(str(count) for count in self.created.values()) + ".")


def distinct(matches, name):
    values = list(matches)
    if len(values) > 1:
        raise SeedError(f"Найдено несколько объектов «{name}». Уточните набор вручную.")
    return values[0] if values else None


@contextmanager
def exclusive(origin, namespace):
    key = sha256(f"{origin}/{namespace}".encode()).hexdigest()[:18]
    directory = Path(gettempdir()) / f"taskflow-demo-{key}.lock"
    try:
        directory.mkdir()
    except FileExistsError:
        raise SeedError(f"Уже есть блокировка {directory}. Удалите пустой каталог только после остановки предыдущего запуска.") from None
    try:
        yield
    finally:
        directory.rmdir()


def app_origin(value, allow_remote):
    url = urlsplit(value)
    if (url.scheme not in {"http", "https"} or not url.hostname or url.username is not None
            or url.path not in {"", "/"} or url.query or url.fragment):
        raise SeedError("Укажите origin приложения, например http://127.0.0.1:8080.")
    if url.hostname not in {"127.0.0.1", "localhost", "::1"} and (not allow_remote or url.scheme != "https"):
        raise SeedError("Для удалённого стенда необходимы HTTPS и явный флаг --allow-remote.")
    port = url.port
    host = f"[{url.hostname}]" if ":" in url.hostname else url.hostname
    netloc = f"{host}:{port}" if port and port != {"http": 80, "https": 443}[url.scheme] else host
    return urlunsplit((url.scheme, netloc, "", "", ""))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", default="http://127.0.0.1:8080")
    parser.add_argument("--namespace", default="showcase", help="Stable suffix for demo accounts and data")
    parser.add_argument("--password-file", type=Path, help="Read the demo password from a private file outside Git")
    parser.add_argument("--reference-date", type=date.fromisoformat, default=date.today())
    parser.add_argument("--timeout", type=float, default=20)
    parser.add_argument("--verify-only", action="store_true", help="Verify using existing accounts without creating records")
    parser.add_argument("--allow-remote", action="store_true", help="Allow a non-loopback HTTPS deployment")
    args = parser.parse_args()
    try:
        if not re.fullmatch(r"[a-z][a-z0-9-]{2,23}", args.namespace):
            raise SeedError("--namespace: от 3 до 24 строчных латинских букв, цифр и дефисов, начиная с буквы.")
        if not 0 < args.timeout <= 300:
            raise SeedError("--timeout должен быть больше нуля и не превышать 300 секунд.")
        origin = app_origin(args.origin, args.allow_remote)
        password = args.password_file.read_text(encoding="utf-8-sig").rstrip("\r\n") if args.password_file else (
            os.environ.get("TASKFLOW_DEMO_PASSWORD") or getpass("Пароль демонстрационных аккаунтов: ")
        )
        if len(password) < 12 or not password.strip():
            raise SeedError("Задайте отдельный пароль для демо длиной не менее 12 символов.")
        with exclusive(origin, args.namespace):
            seed = Seed(origin, args.namespace, args.timeout, args.reference_date, args.verify_only)
            Api(origin, args.timeout).get("/health")
            seed.accounts(password)
            members = seed.structure()
            plans = list(catalogue())
            seed.populate(plans)
            seed.verify(plans, members)
    except (SeedError, OSError, ValueError, EOFError, KeyboardInterrupt) as error:
        print(f"Наполнение остановлено. {error}" if isinstance(error, SeedError)
              else "Наполнение остановлено. Проверьте параметры, доступ к файлу пароля и соединение.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
