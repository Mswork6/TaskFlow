"""Check inbox and multiple placements through Caddy in Chrome."""

import argparse

from playwright.sync_api import expect, sync_playwright

from boards_browser import login, register
from tasks_browser import api, board, column, details


def choose(dialog, field, value):
    dialog.get_by_role("combobox", name=field).click()
    dialog.get_by_role("option", name=value, exact=True).click()


def inbox_action(page, title, action):
    page.get_by_role("button", name=f"Действия задачи «{title}»").click()
    page.get_by_role("menuitem", name=action, exact=True).click()


def add_inbox(page, title):
    page.get_by_label("Название новой задачи").fill(title)
    page.get_by_role("button", name="Добавить карточку", exact=True).click()
    expect(page.get_by_role("button", name=title, exact=True)).to_be_visible()
    expect(page.get_by_label("Название новой задачи")).to_have_value("")


def run(browser, origin):
    owner_session = browser.new_context(viewport={"width": 1440, "height": 900})
    member_session = browser.new_context(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True)
    owner = login(owner_session, origin, register(owner_session, origin))
    member_credentials = register(member_session, origin)
    member = login(member_session, origin, member_credentials)
    errors = []
    for page in (owner, member):
        page.on("pageerror", lambda error: errors.append(str(error)))

    expect(owner.get_by_text("Во входящих пока нет задач.")).to_be_visible()
    add_inbox(owner, "Удалить черновик")
    inbox_action(owner, "Удалить черновик", "Распределить на доску")
    modal = owner.get_by_role("dialog", name="Распределить на доску")
    expect(modal.get_by_text("Сначала создайте доску.")).to_be_visible()
    modal.get_by_role("button", name="Закрыть диалог").click()
    expect(modal).not_to_be_visible()
    inbox_action(owner, "Удалить черновик", "Удалить задачу")
    confirm = owner.get_by_role("dialog", name="Удалить задачу из входящих?")
    confirm.get_by_role("button", name="Отмена").click()
    expect(confirm).not_to_be_visible()
    expect(owner.get_by_role("button", name="Удалить черновик", exact=True)).to_be_visible()
    inbox_action(owner, "Удалить черновик", "Удалить задачу")
    confirm.get_by_role("button", name="Удалить задачу", exact=True).click()
    expect(owner.locator('.inbox-row').filter(has_text="Удалить черновик")).to_have_count(0)

    personal, _ = board(owner_session, origin, "Личный план", "personal", ["Черновики", "Готово"])
    shared, shared_columns = board(owner_session, origin, "Рабочий спринт", "shared", ["Очередь", "В работе"])
    shared_other, _ = board(owner_session, origin, "Командный план", "shared", ["Запланировано"])
    empty, _ = board(owner_session, origin, "Пустая доска", "personal", [])
    member_id = api(member_session, origin, "GET", "/auth/me")["id"]
    for target in (shared, shared_other):
        api(owner_session, origin, "POST", f"/boards/{target['id']}/members", {"email": member_credentials["email"]}, 201)
    owner.reload()
    add_inbox(owner, "Выпустить сборку")
    expect(member.get_by_role("button", name="Выпустить сборку")).to_have_count(0)
    task = api(owner_session, origin, "GET", "/inbox")[0]
    editor = details(owner, task["title"])
    expect(editor.get_by_text("Размещения", exact=True)).to_have_count(0)
    expect(editor.get_by_label("Исполнитель")).to_have_count(0)
    editor.get_by_label("Описание").fill("Общее описание")
    editor.get_by_role("button", name="Сохранить", exact=True).click()
    expect(editor.get_by_text("Изменения сохранены.")).to_be_visible()
    editor.get_by_role("button", name="Распределить на доску").click()
    modal = owner.get_by_role("dialog", name="Распределить на доску")
    choose(modal, "Доска", empty["name"])
    expect(modal.get_by_text("Сначала создайте колонку на этой доске.")).to_be_visible()
    choose(modal, "Доска", personal["name"])
    choose(modal, "Колонка", "Черновики")
    choose(modal, "Доска", shared["name"])
    expect(modal.get_by_role("button", name="Распределить", exact=True)).to_be_disabled()
    choose(modal, "Доска", personal["name"])
    choose(modal, "Колонка", "Черновики")
    endpoint = f"**/api/v1/tasks/{task['id']}/placements"
    owner.route(endpoint, lambda route: route.fulfill(status=503, json={"code": "unavailable"}), times=1)
    modal.get_by_role("button", name="Распределить", exact=True).click()
    expect(modal.get_by_role("alert")).to_contain_text("Не удалось распределить задачу")
    expect(modal.get_by_role("combobox", name="Доска")).to_have_text(personal["name"])
    expect(modal.get_by_role("combobox", name="Колонка")).to_have_text("Черновики")
    assert api(owner_session, origin, "GET", "/inbox")[0]["id"] == task["id"]
    modal.get_by_role("button", name="Распределить", exact=True).click()
    expect(owner.get_by_text("Задача размещена на доске.")).to_be_visible()
    expect(owner).to_have_url(f"{origin}/inbox")
    expect(owner.locator('.inbox-row').filter(has_text=task["title"])).to_have_count(0)

    owner.goto(f"{origin}/boards/{personal['id']}")
    editor = details(owner, task["title"])
    expect(editor.get_by_text("Текущая доска")).to_be_visible()
    expect(editor.get_by_label("Описание")).to_have_value("Общее описание")
    for target, lane in ((shared, "Очередь"), (shared_other, "Запланировано")):
        editor.get_by_role("button", name="Добавить на доску", exact=True).click()
        add = owner.get_by_role("dialog", name="Добавить на доску")
        add.get_by_role("combobox", name="Доска").click()
        expect(add.get_by_role("option", name=personal["name"], exact=True)).to_have_count(0)
        add.get_by_role("option", name=target["name"], exact=True).click()
        choose(add, "Колонка", lane)
        add.get_by_role("button", name="Добавить", exact=True).click()
        expect(add).not_to_be_visible()
        expect(editor.get_by_role("button", name=target["name"], exact=True)).to_be_visible()
    editor.get_by_role("button", name="Закрыть диалог").click()
    expect(owner.get_by_role("button", name=f"Размещения задачи «{task['title']}»: 3")).to_be_visible()
    owner.get_by_role("button", name=f"Размещения задачи «{task['title']}»: 3").click()
    placements = editor.get_by_role("region", name="Размещения")
    expect(placements.get_by_role("listitem")).to_have_count(3)
    placements.get_by_role("button", name=shared["name"], exact=True).click()
    expect(owner).to_have_url(f"{origin}/boards/{shared['id']}")

    # Inbox panel over the open board: reveal, drag into columns, error return.
    owner.goto(f"{origin}/boards/{personal['id']}")
    api(owner_session, origin, "POST", "/tasks", {"title": "Из панели"}, 201)
    api(owner_session, origin, "POST", "/tasks", {"title": "Вернётся"}, 201)
    nav = owner.get_by_role("navigation", name="Основная навигация")
    toggle = nav.get_by_role("button", name="Входящие")
    panel = owner.locator("#inbox-panel")
    toggle.click()
    expect(panel.get_by_role("button", name="Из панели", exact=True)).to_be_visible()
    expect(panel.get_by_role("button", name="Вернётся", exact=True)).to_be_visible()
    expect(owner.get_by_role("heading", name="Личный план", level=1)).to_be_visible()
    expect(panel.get_by_role("button", name="Закрыть панель входящих")).to_be_focused()
    page.wait_for_timeout(300)  # let the reveal transition finish before measuring drag coordinates

    def drag_from_panel(title, destination):
        grip = panel.get_by_role("button", name=f"Перетащить задачу «{title}» на доску")
        start, end = grip.bounding_box(), destination.bounding_box()
        assert start and end
        owner.mouse.move(start["x"] + start["width"] / 2, start["y"] + start["height"] / 2)
        owner.mouse.down()
        owner.mouse.move(end["x"] + end["width"] / 2, end["y"] + end["height"] / 2, steps=20)
        owner.mouse.up()

    drag_from_panel("Из панели", column(owner, "Готово"))
    expect(column(owner, "Готово").get_by_role("button", name="Из панели", exact=True)).to_be_visible()
    expect(panel.get_by_role("button", name="Из панели", exact=True)).to_have_count(0)

    endpoint = "**/api/v1/tasks/*/placements"
    owner.route(endpoint, lambda route: route.fulfill(status=503, json={"code": "unavailable"}), times=1)
    drag_from_panel("Вернётся", column(owner, "Черновики"))
    expect(panel.get_by_role("button", name="Вернётся", exact=True)).to_be_visible()
    expect(column(owner, "Черновики").get_by_role("button", name="Вернётся", exact=True)).to_have_count(0)
    owner.wait_for_timeout(300)  # let the return flight settle before further interaction

    # The placement dialog stays available as the alternative way to place.
    inbox_action(owner, "Вернётся", "Распределить на доску")
    modal = owner.get_by_role("dialog", name="Распределить на доску")
    choose(modal, "Доска", personal["name"])
    choose(modal, "Колонка", "Готово")
    modal.get_by_role("button", name="Распределить", exact=True).click()
    expect(owner.get_by_text("Задача размещена на доске.")).to_be_visible()
    expect(column(owner, "Готово").get_by_role("button", name="Вернётся", exact=True)).to_be_visible()
    expect(panel.get_by_role("button", name="Вернётся", exact=True)).to_have_count(0)

    panel.get_by_role("button", name="Закрыть панель входящих").click()
    expect(toggle).to_have_attribute("aria-expanded", "false")
    expect(owner.get_by_role("heading", name="Личный план", level=1)).to_be_visible()
    owner.reload()
    expect(column(owner, "Готово").get_by_role("button", name="Из панели", exact=True)).to_be_visible()
    expect(column(owner, "Готово").get_by_role("button", name="Вернётся", exact=True)).to_be_visible()

    member.goto(f"{origin}/boards/{shared['id']}")
    expect(member.get_by_role("button", name=f"Размещения задачи «{task['title']}»: 2")).to_be_visible()
    editor = details(member, task["title"])
    expect(editor.get_by_role("button", name="Добавить на доску", exact=True)).to_have_count(0)
    expect(editor.get_by_text(personal["name"], exact=True)).to_have_count(0)
    expect(editor.get_by_role("region", name="Размещения").get_by_role("listitem")).to_have_count(2)
    editor.get_by_label("Описание").fill("Описание участника")
    editor.get_by_role("button", name="Сохранить", exact=True).click()
    expect(editor.get_by_text("Изменения сохранены.")).to_be_visible()
    editor.get_by_role("button", name="Закрыть диалог").click()

    member.get_by_role("button", name=f"Действия карточки «{task['title']}»").click()
    member.get_by_role("menuitem", name="Переместить карточку").click()
    move = member.get_by_role("dialog", name="Переместить карточку")
    choose(move, "Колонка", "В работе")
    move.get_by_role("button", name="Переместить", exact=True).click()
    expect(column(member, "В работе").get_by_role("button", name=task["title"], exact=True)).to_be_visible()
    after = api(owner_session, origin, "GET", f"/tasks/{task['id']}")
    assert after["description"] == "Описание участника"
    assert len(after["placements"]) == 3
    assert next(item for item in after["placements"] if item["board_id"] == shared["id"])["column_id"] == shared_columns["В работе"]["id"]
    owner.goto(f"{origin}/boards/{personal['id']}")
    expect(column(owner, "Черновики").get_by_role("button", name=task["title"], exact=True)).to_be_visible()
    expect(details(owner, task["title"]).get_by_label("Описание")).to_have_value("Описание участника")

    api(owner_session, origin, "DELETE", f"/boards/{shared_other['id']}/members/{member_id}", status=204)
    member.reload()
    expect(member.get_by_role("button", name=f"Размещения задачи «{task['title']}»: 2")).to_have_count(0)
    editor = details(member, task["title"])
    expect(editor.get_by_role("region", name="Размещения").get_by_role("listitem")).to_have_count(1)
    expect(editor.get_by_text(shared_other["name"], exact=True)).to_have_count(0)
    assert not errors, errors
    owner_session.close()
    member_session.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", required=True)
    args = parser.parse_args()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome")
        run(browser, args.origin.rstrip("/"))
        browser.close()
    print("Inbox, board placement and visibility checks passed on desktop and mobile.")
