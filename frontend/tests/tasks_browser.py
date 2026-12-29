"""Exercise board tasks and placements through Caddy against an isolated database."""

import argparse
from datetime import date
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright

from boards_browser import csrf, login, register


def api(context, origin, method, path, data=None, status=200):
    response = context.request.fetch(f"{origin}/api/v1{path}", method=method, data=data, headers=csrf(origin))
    assert response.status == status, f"{method} {path}: HTTP {response.status}"
    return response.json() if status not in (204, 404) else None


def board(context, origin, name, kind, names):
    result = api(context, origin, "POST", "/boards", {"name": name, "type": kind}, 201)
    columns = {
        name: api(context, origin, "POST", f"/boards/{result['id']}/columns", {"name": name}, 201)
        for name in names
    }
    return result, columns


def column(page, name):
    return page.get_by_role("region", name=name, exact=True)


def card(page, title):
    return page.locator(".task-card").filter(has=page.get_by_role("button", name=title, exact=True))


def tasks_in(page, name, titles):
    cards = column(page, name).locator(".task-title")
    if titles:
        expect(cards).to_have_text(titles)
    else:
        expect(cards).to_have_count(0)


def open_board(page, board_data):
    nav = page.get_by_role("navigation", name="Основная навигация")
    nav.get_by_role("link", name=board_data["name"], exact=True).click()
    expect(page.get_by_role("heading", name=board_data["name"], level=1)).to_be_visible()


def details(page, title):
    card(page, title).get_by_role("button", name=title, exact=True).click()
    dialog = page.get_by_role("dialog", name="Задача", exact=True)
    expect(dialog.get_by_label("Название")).to_have_value(title)
    return dialog


def create_cards(page, column_name, titles):
    target = column(page, column_name)
    target.get_by_role("button", name="Добавить задачу").click()
    field = target.get_by_label("Название")
    expect(field).to_be_focused()
    expect(field).to_have_value("")
    for index, title in enumerate(titles):
        field.fill(title)
        if index == 0:
            api = "**/api/v1/tasks"
            reject = lambda route: route.fulfill(status=503, json={"code": "unavailable"})
            page.route(api, reject, times=1)
            field.press("Enter")
            expect(target.get_by_role("alert")).to_be_visible()
            expect(field).to_have_value(title)
            page.unroute(api, reject)
        field.press("Enter")
        expect(target.get_by_role("button", name=title, exact=True)).to_be_visible()
        # The form stays open for the next task; the title is cleared and focused again.
        expect(field).to_be_focused()
        expect(field).to_have_value("")
        expect(target.get_by_role("button", name="Добавить задачу")).not_to_be_visible()
    field.press("Escape")
    expect(target.get_by_role("button", name="Добавить задачу")).to_be_visible()
    expect(target.get_by_label("Название")).to_have_count(0)


def drag(page, title, destination):
    grip = page.get_by_role("button", name=f"Перетащить карточку «{title}»")
    expect(grip).to_have_attribute("aria-disabled", "false")
    start, end = grip.bounding_box(), destination.bounding_box()
    assert start and end
    page.mouse.move(start["x"] + start["width"] / 2, start["y"] + start["height"] / 2)
    page.mouse.down()
    page.mouse.move(end["x"] + end["width"] / 2, end["y"] + end["height"] / 2, steps=20)
    page.mouse.up()


def menu(page, title, action):
    card(page, title).get_by_role("button", name=f"Действия карточки «{title}»").click()
    card(page, title).get_by_role("menuitem", name=action, exact=True).click()


def choose(dialog, field, option):
    dialog.get_by_role("combobox", name=field, exact=True).click()
    dialog.get_by_role("option", name=option, exact=True).click()


def remove_card(page, title):
    menu(page, title, "Удалить карточку с доски")
    dialog = page.get_by_role("dialog", name="Удалить карточку с доски?")
    expect(dialog.get_by_text("последнее размещение", exact=False)).to_be_visible()
    dialog.get_by_role("button", name="Удалить карточку", exact=True).click()
    expect(card(page, title)).to_have_count(0)


def placement(context, origin, task_id, board_id):
    task = api(context, origin, "GET", f"/tasks/{task_id}")
    return next(item for item in task["placements"] if item["board_id"] == board_id)


def registration_smoke(page, origin):
    page.goto(f"{origin}/settings")
    expect(page).to_have_url(f"{origin}/login")
    page.get_by_role("link", name="Создать аккаунт").click()
    expect(page.get_by_role("heading", name="Регистрация", exact=True)).to_be_visible()
    email = f"tasks-ui-{uuid4().hex}@example.com"
    page.get_by_label("Email").fill(email)
    page.get_by_label("Пароль", exact=True).fill(uuid4().hex)
    expect(page.get_by_label("Email")).to_have_value(email)
    page.get_by_role("button", name="Зарегистрироваться").click()
    expect(page.get_by_text("Аккаунт создан. Теперь войдите.")).to_be_visible()
    page.close()


def linked_board_changes(owner, desktop, origin, related, related_column, email, member_id):
    for action in ("состав", "колонка", "доска"):
        source, columns = board(desktop, origin, f"Проверка связей: {action}", "shared", ("Исходная",))
        api(desktop, origin, "POST", f"/boards/{source['id']}/members", {"email": email}, 201)
        title = f"Связанная задача: {action}"
        task = api(desktop, origin, "POST", "/tasks", {
            "title": title, "board_id": source["id"], "column_id": columns["Исходная"]["id"], "assignee_id": member_id,
        }, 201)
        api(desktop, origin, "POST", f"/tasks/{task['id']}/placements",
            {"board_id": related["id"], "column_id": related_column["id"]}, 201)
        owner.goto(f"{origin}/boards/{source['id']}")
        open_board(owner, related)
        expect(card(owner, title).locator(".task-assignee")).to_have_text(email)
        open_board(owner, source)
        if action == "состав":
            owner.get_by_role("button", name="Участники", exact=True).click()
            owner.get_by_role("button", name=f"Исключить {email}", exact=True).click()
            owner.get_by_role("dialog", name="Исключить участника?").get_by_role("button", name="Исключить").click()
            expect(owner.get_by_text("исключён.", exact=False)).to_be_visible()
            owner.keyboard.press("Escape")
        elif action == "колонка":
            owner.get_by_role("button", name="Действия колонки «Исходная»").click()
            owner.get_by_role("menuitem", name="Удалить колонку", exact=True).click()
            owner.get_by_role("dialog", name="Удалить колонку?").get_by_role("button", name="Удалить колонку").click()
            expect(owner.get_by_text("На доске пока нет колонок.")).to_be_visible()
        else:
            owner.get_by_role("button", name="Действия доски", exact=True).click()
            owner.get_by_role("menuitem", name="Удалить доску", exact=True).click()
            owner.get_by_role("dialog", name="Удалить доску?").get_by_role("button", name="Удалить доску").click()
            expect(owner).to_have_url(f"{origin}/inbox")
        open_board(owner, related)
        expect(card(owner, title)).to_be_visible()
        expect(card(owner, title).locator(".task-assignee")).to_have_count(0)


def run(browser, origin):
    desktop = browser.new_context(viewport={"width": 1440, "height": 900})
    mobile = browser.new_context(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True)
    registration_smoke(desktop.new_page(), origin)
    owner_credentials, member_credentials = register(desktop, origin), register(mobile, origin)
    owner, member = login(desktop, origin, owner_credentials), login(mobile, origin, member_credentials)
    page_errors = []
    for page in (owner, member):
        page.set_default_timeout(10_000)
        page.on("pageerror", lambda error: page_errors.append(str(error)))

    source, cols = board(desktop, origin, "Спринт задач", "shared", ("Очередь", "Работа"))
    related, related_cols = board(desktop, origin, "Роадмап задач", "shared", ("Планы",))
    personal, personal_cols = board(desktop, origin, "Личная доска задач", "personal", ("Личное",))
    member_id = api(desktop, origin, "POST", f"/boards/{source['id']}/members",
                    {"email": member_credentials["email"]}, 201)["id"]
    owner_id = source["owner_id"]
    source_url = f"{origin}/boards/{source['id']}"
    owner.goto(source_url)
    create_cards(owner, "Очередь", ["Подготовить выпуск", "Проверить выпуск"])
    tasks_in(owner, "Очередь", ["Подготовить выпуск", "Проверить выпуск"])
    expect(card(owner, "Подготовить выпуск").locator(".task-card-meta-frame")).to_have_attribute("data-show", "false")

    source_state = api(desktop, origin, "GET", f"/boards/{source['id']}")
    original = source_state["columns"][0]["cards"][0]
    task_id, placement_id = original["task_id"], original["id"]
    move_url = f"{origin}/api/v1/placements/{placement_id}"
    with owner.expect_response(lambda response: response.url == move_url and response.ok):
        drag(owner, "Подготовить выпуск", card(owner, "Проверить выпуск"))
    tasks_in(owner, "Очередь", ["Проверить выпуск", "Подготовить выпуск"])
    with owner.expect_response(lambda response: response.url == move_url and response.ok):
        drag(owner, "Подготовить выпуск", column(owner, "Работа").locator(".column-card-area"))
    tasks_in(owner, "Работа", ["Подготовить выпуск"])
    assert placement(desktop, origin, task_id, source["id"])["column_id"] == cols["Работа"]["id"]

    dialog = details(owner, "Подготовить выпуск")
    assert 640 <= dialog.evaluate("(element) => element.offsetWidth") <= 720
    dialog.get_by_label("Название").fill("Несохранённое название")
    owner.keyboard.press("Escape")
    guard = owner.get_by_role("dialog", name="Закрыть без сохранения?")
    expect(guard).to_be_visible()
    guard.get_by_role("button", name="Продолжить редактирование").click()
    expect(dialog.get_by_label("Название")).to_have_value("Несохранённое название")
    dialog.get_by_label("Название").fill("Подготовить выпуск")
    dialog.get_by_label("Описание").fill("Проверить черновик релиза")
    choose(dialog, "Приоритет", "Высокий")
    dialog.get_by_role("button", name="Срок выполнения Выбрать дату").click()
    dialog.get_by_role("dialog", name="Календарь").locator('[aria-current="date"]').click()
    due = date.today().isoformat()
    choose(dialog, "Исполнитель", owner_credentials["email"])
    task_url = f"{origin}/api/v1/tasks/{task_id}"
    interrupted = []

    def fail_save(route):
        if route.request.method == "PATCH":
            interrupted.append(route.request.post_data_json)
            route.abort("connectionreset")
        else:
            route.continue_()

    owner.route(task_url, fail_save)
    dialog.get_by_role("button", name="Сохранить", exact=True).click()
    expect(dialog.get_by_text("Проверьте подключение", exact=False)).to_be_visible()
    expect(dialog.get_by_label("Описание")).to_have_value("Проверить черновик релиза")
    expect(dialog.get_by_role("combobox", name="Исполнитель")).to_have_text(owner_credentials["email"])
    assert len(interrupted) == 1
    owner.unroute(task_url, fail_save)
    with owner.expect_response(lambda response: response.url == task_url and response.request.method == "PATCH") as saved:
        dialog.get_by_role("button", name="Сохранить", exact=True).click()
    assert saved.value.ok
    assert saved.value.request.post_data_json == {
        "description": "Проверить черновик релиза", "priority": "high", "due_date": due,
        "assignee_id": owner_id, "board_id": source["id"],
    }
    expect(dialog.get_by_role("status").filter(has_text="Изменения сохранены.")).to_be_visible()
    owner.keyboard.press("Escape")
    expect(card(owner, "Подготовить выпуск").get_by_title("Есть описание")).to_be_visible()
    expect(card(owner, "Подготовить выпуск")).to_contain_text("Высокий")
    expect(card(owner, "Подготовить выпуск").locator("time")).to_have_attribute("datetime", due)
    expect(card(owner, "Подготовить выпуск")).to_contain_text(owner_credentials["email"])

    for dest, target in ((related, related_cols["Планы"]), (personal, personal_cols["Личное"])):
        api(desktop, origin, "POST", f"/tasks/{task_id}/placements",
            {"board_id": dest["id"], "column_id": target["id"]}, 201)
    open_board(owner, related)
    tasks_in(owner, "Планы", ["Подготовить выпуск"])
    open_board(owner, personal)
    private = details(owner, "Подготовить выпуск")
    expect(private.get_by_label("Исполнитель")).to_have_count(0)
    expect(private.get_by_text(owner_credentials["email"])).to_have_count(0)
    owner.keyboard.press("Escape")
    expect(card(owner, "Подготовить выпуск").locator(".task-assignee")).to_have_count(0)
    open_board(owner, source)

    member.goto(source_url)
    mobile_detail = details(member, "Подготовить выпуск")
    assert mobile_detail.evaluate("(element) => [element.offsetWidth, element.offsetHeight]") == [390, 844]
    expect(mobile_detail.get_by_role("button", name="Удалить задачу целиком")).to_have_count(0)
    mobile_detail.get_by_label("Название").fill("Подготовить релиз")
    with member.expect_response(lambda response: response.url == task_url and response.request.method == "PATCH") as renamed:
        mobile_detail.get_by_role("button", name="Сохранить", exact=True).click()
    assert renamed.value.ok and renamed.value.request.post_data_json == {"title": "Подготовить релиз"}
    expect(mobile_detail.get_by_role("status").filter(has_text="Изменения сохранены.")).to_be_visible()
    expect(mobile_detail.get_by_role("combobox", name="Исполнитель")).to_have_text(owner_credentials["email"])
    member.keyboard.press("Escape")
    menu(member, "Подготовить релиз", "Переместить карточку")
    move = member.get_by_role("dialog", name="Переместить карточку")
    choose(move, "Колонка", "Очередь")
    move.get_by_label("Позиция").fill("1")

    def moved_concurrently(route):
        route.fulfill(status=409, json={"code": "placement_position_out_of_range", "message": "Test conflict"})

    member.route(move_url, moved_concurrently)
    with member.expect_response(lambda response: response.url.endswith(f"/boards/{source['id']}") and response.ok):
        move.get_by_role("button", name="Переместить", exact=True).click()
    expect(move.get_by_text("Порядок карточек изменился.", exact=False)).to_be_visible()
    expect(move.get_by_label("Позиция")).to_have_value("1")
    member.unroute(move_url, moved_concurrently)
    with member.expect_response(lambda response: response.url == move_url and response.ok):
        move.get_by_role("button", name="Переместить", exact=True).click()
    tasks_in(member, "Очередь", ["Подготовить релиз", "Проверить выпуск"])
    assert placement(desktop, origin, task_id, related["id"])["column_id"] == related_cols["Планы"]["id"]
    open_board(owner, related)
    tasks_in(owner, "Планы", ["Подготовить релиз"])

    open_board(owner, source)
    dialog = details(owner, "Подготовить релиз")
    choose(dialog, "Исполнитель", member_credentials["email"])
    dialog.get_by_role("button", name="Сохранить", exact=True).click()
    expect(dialog.get_by_role("status").filter(has_text="Изменения сохранены.")).to_be_visible()
    owner.keyboard.press("Escape")
    open_board(owner, related)
    dialog = details(owner, "Подготовить релиз")
    expect(dialog.get_by_text("Текущий исполнитель не входит в состав этой доски.")).to_be_visible()
    dialog.get_by_label("Описание").fill("Обновление с роадмапа")
    expect(dialog.get_by_role("button", name="Сохранить", exact=True)).to_be_enabled()
    with owner.expect_response(lambda response: response.url == task_url and response.request.method == "PATCH") as shared_save:
        dialog.get_by_role("button", name="Сохранить", exact=True).click()
    assert shared_save.value.request.post_data_json == {"description": "Обновление с роадмапа"}
    expect(dialog.get_by_role("status").filter(has_text="Изменения сохранены.")).to_be_visible()
    choose(dialog, "Исполнитель", "Не назначен")
    with owner.expect_response(lambda response: response.url == task_url and response.request.method == "PATCH") as cleared:
        dialog.get_by_role("button", name="Сохранить", exact=True).click()
    assert cleared.value.ok
    assert cleared.value.request.post_data_json == {"assignee_id": None, "board_id": related["id"]}
    expect(dialog.get_by_role("status").filter(has_text="Изменения сохранены.")).to_be_visible()
    owner.keyboard.press("Escape")
    open_board(owner, source)
    dialog = details(owner, "Подготовить релиз")
    expect(dialog.get_by_label("Описание")).to_have_value("Обновление с роадмапа")
    expect(dialog.get_by_role("combobox", name="Исполнитель")).to_have_text("Не назначен")
    choose(dialog, "Исполнитель", member_credentials["email"])
    dialog.get_by_role("button", name="Сохранить", exact=True).click()
    expect(dialog.get_by_text("Изменения сохранены.")).to_be_visible()
    owner.keyboard.press("Escape")
    remove_card(owner, "Подготовить релиз")
    open_board(owner, related)
    expect(card(owner, "Подготовить релиз").locator(".task-assignee")).to_have_count(0)
    dialog = details(owner, "Подготовить релиз")
    dialog.get_by_role("button", name="Удалить задачу целиком").click()
    delete = owner.get_by_role("dialog", name="Удалить задачу целиком?")
    delete.get_by_role("button", name="Удалить задачу целиком").click()
    expect(card(owner, "Подготовить релиз")).to_have_count(0)
    api(desktop, origin, "GET", f"/tasks/{task_id}", status=404)
    open_board(owner, personal)
    tasks_in(owner, "Личное", [])

    api(desktop, origin, "POST", f"/boards/{related['id']}/members", {"email": member_credentials["email"]}, 201)
    member.goto(source_url)
    create_cards(member, "Работа", ["Задача участника"])
    member_board = api(mobile, origin, "GET", f"/boards/{source['id']}")
    member_task = member_board["columns"][1]["cards"][0]["task_id"]
    api(mobile, origin, "POST", f"/tasks/{member_task}/placements",
        {"board_id": related["id"], "column_id": related_cols["Планы"]["id"]}, 201)
    api(desktop, origin, "DELETE", f"/boards/{related['id']}/members/{member_id}", status=204)
    dialog = details(member, "Задача участника")
    dialog.get_by_role("button", name="Удалить задачу целиком").click()
    denied = member.get_by_role("dialog", name="Удалить задачу целиком?")
    denied.get_by_role("button", name="Удалить задачу целиком").click()
    expect(denied.get_by_text("Действие недоступно.", exact=False)).to_be_visible()
    expect(denied.get_by_text(related["name"], exact=False)).to_have_count(0)
    denied.get_by_role("button", name="Отмена").click()
    member.keyboard.press("Escape")
    open_board(owner, related)
    remove_card(owner, "Задача участника")
    member.goto(source_url)
    dialog = details(member, "Задача участника")
    dialog.get_by_role("button", name="Удалить задачу целиком").click()
    member.get_by_role("dialog", name="Удалить задачу целиком?").get_by_role("button", name="Удалить задачу целиком").click()
    expect(card(member, "Задача участника")).to_have_count(0)
    api(desktop, origin, "GET", f"/tasks/{member_task}", status=404)

    open_board(owner, source)
    source_state = api(desktop, origin, "GET", f"/boards/{source['id']}")
    last = source_state["columns"][0]["cards"][0]["task_id"]
    remove_card(owner, "Проверить выпуск")
    api(desktop, origin, "GET", f"/tasks/{last}", status=404)

    linked_board_changes(owner, desktop, origin, related, related_cols["Планы"], member_credentials["email"], member_id)

    assert not page_errors, page_errors
    desktop.close()
    mobile.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", required=True, help="Caddy origin for an isolated test database")
    options = parser.parse_args()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome")
        run(browser, options.origin.rstrip("/"))
        browser.close()
    print("Browser checks passed for board tasks, access, desktop and mobile.")
