"""Check realtime WebSocket synchronization through Caddy in Chrome.

Two users work on a shared board while an external client (personal Bearer
token, the same REST path MCP uses) edits tasks; no page reloads anywhere.
"""

import argparse
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright

from boards_browser import csrf, login, register
from tasks_browser import api, board, column, details, drag


def bearer(context, origin, method, path, data=None, status=200):
    headers = {"Authorization": f"Bearer {context.token}"}
    response = context.request.fetch(f"{origin}/api/v1{path}", method=method, data=data, headers=headers)
    assert response.status == status, f"{method} {path}: HTTP {response.status}"
    return response.json() if status != 204 else None


def issue_token(context, origin):
    response = context.request.fetch(f"{origin}/api/v1/account/api-token", method="POST", headers=csrf(origin))
    assert response.status == 201, f"token issue: HTTP {response.status}"
    context.token = response.json()["token"]


def menu_item(page, menu, command):
    page.get_by_role("button", name=menu, exact=True).click()
    page.get_by_role("menuitem", name=command, exact=True).click()


def run(browser, origin):
    owner_context = browser.new_context(viewport={"width": 1440, "height": 900})
    member_context = browser.new_context(viewport={"width": 1440, "height": 900})
    owner = login(owner_context, origin, register(owner_context, origin))
    member_credentials = register(member_context, origin)
    member = login(member_context, origin, member_credentials)
    errors = []
    for page in (owner, member):
        page.on("pageerror", lambda error: errors.append(str(error)))

    shared, columns = board(owner_context, origin, "Совместный спринт", "shared", ["Очередь", "В работе", "Готово"])
    extra, _ = board(owner_context, origin, "Роадмап", "shared", ["Запланировано"])
    member_id = api(member_context, origin, "GET", "/auth/me")["id"]
    for target in (shared, extra):
        api(owner_context, origin, "POST", f"/boards/{target['id']}/members", {"email": member_credentials["email"]}, 201)
    issue_token(owner_context, origin)
    issue_token(member_context, origin)

    owner.goto(f"{origin}/boards/{shared['id']}")
    member.goto(f"{origin}/boards/{shared['id']}")
    expect(owner.get_by_role("heading", name="Совместный спринт", level=1)).to_be_visible()
    expect(member.get_by_role("heading", name="Совместный спринт", level=1)).to_be_visible()

    # 1. Owner creates a card; the member sees it appear without a reload.
    queue = column(owner, "Очередь")
    queue.get_by_role("button", name="Добавить задачу").click()
    field = queue.get_by_label("Название")
    field.fill("Живая задача")
    field.press("Enter")
    expect(column(member, "Очередь").get_by_role("button", name="Живая задача", exact=True)).to_be_visible()

    # 2. Owner renames a column; the member sees the new heading.
    menu_item(owner, "Действия колонки «В работе»", "Переименовать")
    rename = owner.get_by_role("dialog", name="Переименовать колонку")
    rename.get_by_label("Название").fill("Проверка")
    rename.get_by_role("button", name="Сохранить").click()
    expect(column(member, "Проверка").get_by_role("heading", name="Проверка", level=2)).to_be_visible()

    # 3. The member drags the card; the owner sees the new position.
    drag(member, "Живая задача", column(owner, "Готово"))
    expect(column(owner, "Готово").get_by_role("button", name="Живая задача", exact=True)).to_be_visible()

    # 4. An external client (Bearer token — the same event path as MCP) edits
    #    the task; both open boards update, including the open details dialog.
    live_id = api(owner_context, origin, "GET", f"/tasks?board_id={shared['id']}")["items"][0]["id"]
    editor = details(owner, "Живая задача")
    bearer(member_context, origin, "PATCH", f"/tasks/{live_id}", {"title": "Обновлено агентом"})
    expect(column(member, "Готово").get_by_role("button", name="Обновлено агентом", exact=True)).to_be_visible()
    expect(editor.get_by_label("Название")).to_have_value("Обновлено агентом")

    # 5. The owner has an unsaved draft; an external edit keeps the draft and
    #    offers a way to re-read the actual state.
    editor.get_by_label("Описание").fill("Мой локальный черновик")
    bearer(member_context, origin, "PATCH", f"/tasks/{live_id}", {"description": "Чужое описание"})
    expect(editor.get_by_text("Задача изменена другим пользователем.", exact=False)).to_be_visible()
    expect(editor.get_by_label("Описание")).to_have_value("Мой локальный черновик")
    editor.get_by_role("button", name="Показать актуальные данные").click()
    expect(editor.get_by_label("Название")).to_have_value("Обновлено агентом")
    expect(editor.get_by_label("Описание")).to_have_value("Чужое описание")
    editor.get_by_role("button", name="Закрыть диалог").click()
    expect(editor).not_to_be_visible()

    # 6. One task on several boards: an additional placement shows the badge.
    #    (Adding placements is a web-only operation per the external API allowlist.)
    api(owner_context, origin, "POST", f"/tasks/{live_id}/placements",
        {"board_id": extra["id"], "column_id": api(owner_context, origin, "GET", f"/boards/{extra['id']}")["columns"][0]["id"]}, 201)
    expect(owner.get_by_role("button", name=f"Размещения задачи «Обновлено агентом»: 2")).to_be_visible()
    expect(member.get_by_role("button", name=f"Размещения задачи «Обновлено агентом»: 2")).to_be_visible()

    # 7. Two tabs of one user sync the inbox: an external creation and placement.
    second_tab = owner_context.new_page()
    second_tab.goto(f"{origin}/inbox")
    expect(second_tab.get_by_text("Во входящих пока нет задач.")).to_be_visible()
    bearer(owner_context, origin, "POST", "/tasks", {"title": "Агент создал во входящих"}, 201)
    expect(second_tab.get_by_role("button", name="Агент создал во входящих", exact=True)).to_be_visible()
    inbox_id = api(owner_context, origin, "GET", "/inbox")[0]["id"]
    api(owner_context, origin, "POST", f"/tasks/{inbox_id}/placements",
        {"board_id": shared["id"], "column_id": columns["Очередь"]["id"]}, 201)
    expect(second_tab.locator(".inbox-row")).to_have_count(0)
    expect(column(owner, "Очередь").get_by_role("button", name="Агент создал во входящих", exact=True)).to_be_visible()
    second_tab.close()

    # 8. Removing the member closes the open board for them immediately.
    api(owner_context, origin, "DELETE", f"/boards/{shared['id']}/members/{member_id}", status=204)
    expect(member).to_have_url(f"{origin}/inbox")
    expect(member.get_by_text("Доска больше недоступна.")).to_be_visible()
    nav = member.get_by_role("navigation", name="Основная навигация")
    expect(nav.get_by_role("link", name="Совместный спринт")).to_have_count(0)

    # 9. Renaming a board reaches the remaining users live.
    menu_item(owner, "Действия доски", "Переименовать доску")
    rename = owner.get_by_role("dialog", name="Переименовать доску")
    rename.get_by_label("Название").fill("Спринт финал")
    rename.get_by_role("button", name="Сохранить").click()
    expect(owner.get_by_role("heading", name="Спринт финал", level=1)).to_be_visible()

    # 10. Losing one of two boards keeps the task through the other placement.
    keep, _ = board(owner_context, origin, "Общая база", "shared", ["Старт"])
    drop, _ = board(owner_context, origin, "Временная", "shared", ["Черновик"])
    for target in (keep, drop):
        api(owner_context, origin, "POST", f"/boards/{target['id']}/members", {"email": member_credentials["email"]}, 201)
    keep_column = api(owner_context, origin, "GET", f"/boards/{keep['id']}")["columns"][0]["id"]
    api(owner_context, origin, "POST", "/tasks",
        {"title": "Общая задача", "board_id": keep["id"], "column_id": keep_column}, 201)
    shared_task = api(owner_context, origin, "GET", f"/tasks?board_id={keep['id']}")["items"][0]["id"]
    drop_column = api(owner_context, origin, "GET", f"/boards/{drop['id']}")["columns"][0]["id"]
    api(owner_context, origin, "POST", f"/tasks/{shared_task}/placements", {"board_id": drop["id"], "column_id": drop_column}, 201)

    member.goto(f"{origin}/boards/{keep['id']}")
    member_nav = member.get_by_role("navigation", name="Основная навигация")
    expect(member_nav.get_by_role("link", name="Временная")).to_be_visible()
    expect(member.get_by_role("button", name="Размещения задачи «Общая задача»: 2")).to_be_visible()

    api(owner_context, origin, "DELETE", f"/boards/{drop['id']}/members/{member_id}", status=204)
    expect(member_nav.get_by_role("link", name="Временная")).to_have_count(0)
    expect(member.get_by_role("button", name="Размещения задачи «Общая задача»: 2")).to_have_count(0)
    expect(column(member, "Старт").get_by_role("button", name="Общая задача", exact=True)).to_be_visible()
    member.goto(f"{origin}/boards/{drop['id']}")
    expect(member).to_have_url(f"{origin}/inbox")
    expect(member.get_by_text("Доска больше недоступна.")).to_be_visible()

    # 11. Exclusion from the last available board removes the task entirely.
    member.goto(f"{origin}/boards/{keep['id']}")
    expect(member.get_by_role("heading", name="Общая база", level=1)).to_be_visible()
    api(owner_context, origin, "DELETE", f"/boards/{keep['id']}/members/{member_id}", status=204)
    expect(member).to_have_url(f"{origin}/inbox")
    expect(member.get_by_text("Доска больше недоступна.")).to_be_visible()
    expect(member.get_by_role("button", name="Общая задача", exact=True)).to_have_count(0)
    member.goto(f"{origin}/boards/{keep['id']}")
    expect(member).to_have_url(f"{origin}/inbox")

    assert not errors, errors
    owner_context.close()
    member_context.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", required=True)
    args = parser.parse_args()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome")
        run(browser, args.origin.rstrip("/"))
        browser.close()
    print("Realtime WebSocket sync checks passed for two users, an API client and two tabs.")
