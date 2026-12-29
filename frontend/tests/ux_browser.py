"""Check card geometry and transient UI states through Caddy in Chrome."""

import argparse

from playwright.sync_api import expect, sync_playwright

from boards_browser import login, register
from tasks_browser import api, board, card, choose, column, details, tasks_in


def open_menu(page, title):
    button = card(page, title).get_by_role("button", name=f"Действия карточки «{title}»")
    expect(button).to_have_attribute("aria-disabled", "false")
    card(page, title).evaluate("(element) => Promise.allSettled(element.getAnimations().map(animation => animation.finished))")
    button.scroll_into_view_if_needed()
    before = card(page, title).bounding_box()
    scroll = page.locator(".column-card-area").first.evaluate("(element) => element.scrollTop")
    button.click()
    menu = page.get_by_role("menu", name=f"Действия карточки «{title}»")
    expect(menu).to_be_visible()
    menu_box = menu.bounding_box()
    after = card(page, title).bounding_box()
    assert before == after
    assert scroll == page.locator(".column-card-area").first.evaluate("(element) => element.scrollTop")
    assert menu_box and 0 <= menu_box["x"] < menu_box["x"] + menu_box["width"] <= page.viewport_size["width"]
    assert 0 <= menu_box["y"] < menu_box["y"] + menu_box["height"] <= page.viewport_size["height"]
    return menu, button


def drag_and_hold(page, title, to):
    grip = card(page, title).get_by_role("button", name=f"Перетащить карточку «{title}»")
    expect(grip).to_have_attribute("aria-disabled", "false")
    page.locator(".task-card").evaluate_all(
        "(cards) => Promise.allSettled(cards.flatMap(card => card.getAnimations().map(animation => animation.finished)))"
    )
    start, end = grip.bounding_box(), to.bounding_box()
    assert start and end
    page.mouse.move(start["x"] + start["width"] / 2, start["y"] + start["height"] / 2)
    page.mouse.down()
    page.mouse.move(end["x"] + end["width"] / 2, end["y"] + end["height"] / 2 + 4, steps=20)
    expect(page.locator(".task-drag-preview")).to_contain_text(title)


def desktop_checks(page, origin, workspace, target):
    first = "Проверка анимации"
    extra = "Следующая карточка"
    source = "К выполнению"
    dest = "В работе"
    url = f"{origin}/api/v1/placements/{target}"
    lane = column(page, dest).locator(".column-card-area")
    headers = page.locator(".column-header h2")
    tasks_in(page, source, [first, extra])
    expect(headers).to_have_count(2)
    original = headers.evaluate_all("(nodes) => nodes.map((node) => node.getBoundingClientRect().top)")
    held = []
    page.route(url, lambda route: held.append(route))

    drag_and_hold(page, first, card(page, extra))
    expect(page.locator(".task-drag-preview")).to_contain_text("Высокий")
    expect(page.locator(".task-drag-preview time")).to_have_attribute("datetime", "2028-05-14")
    page.keyboard.press("Escape")
    page.mouse.up()
    tasks_in(page, source, [first, extra])
    assert not held

    drag_and_hold(page, first, card(page, extra))
    page.mouse.up()
    tasks_in(page, source, [extra, first])
    expect(page.get_by_text("Сохраняем положение карточки…")).to_be_visible()
    assert original == headers.evaluate_all("(nodes) => nodes.map((node) => node.getBoundingClientRect().top)")
    assert held and held[0].request.post_data_json["position"] == 1
    held.pop().continue_()
    expect(page.get_by_text("Сохраняем положение карточки…")).to_have_count(0)

    drag_and_hold(page, first, lane)
    page.mouse.up()
    tasks_in(page, dest, [first])
    expect(page.get_by_text("Сохраняем положение карточки…")).to_be_visible()
    assert held and held[0].request.post_data_json["position"] == 0
    held.pop().fulfill(status=409, json={"code": "placement_position_out_of_range", "message": "Test conflict"})
    tasks_in(page, source, [extra, first])
    expect(page.get_by_text("Порядок карточек изменился.", exact=False)).to_be_visible()
    assert original == headers.evaluate_all("(nodes) => nodes.map((node) => node.getBoundingClientRect().top)")

    drag_and_hold(page, first, lane)
    page.mouse.up()
    tasks_in(page, dest, [first])
    expect(page.get_by_text("Сохраняем положение карточки…")).to_be_visible()
    assert held
    held.pop().continue_()
    expect(page.get_by_text("Сохраняем положение карточки…")).to_have_count(0)
    page.unroute(url)

    for title in (extra, first):
        menu, button = open_menu(page, title)
        page.keyboard.press("Escape")
        expect(menu).not_to_be_visible()
        expect(button).to_be_focused()
    menu, _ = open_menu(page, first)
    page.get_by_role("heading", name=workspace["name"]).click()
    expect(menu).not_to_be_visible()

    menu, _ = open_menu(page, first)
    menu.get_by_role("menuitem", name="Переместить карточку").click()
    move = page.get_by_role("dialog", name="Переместить карточку")
    choose(move, "Колонка", source)
    page.mouse.click(12, 100)
    discard = page.get_by_role("dialog", name="Закрыть без сохранения?")
    expect(discard).to_be_visible()
    discard.get_by_role("button", name="Закрыть без сохранения", exact=True).click()
    expect(discard).to_have_attribute("data-closing", "true")
    expect(discard).to_have_count(0)
    menu, _ = open_menu(page, first)
    menu.get_by_role("menuitem", name="Удалить карточку с доски").click()
    deletion = page.get_by_role("dialog", name="Удалить карточку с доски?")
    page.mouse.click(12, 100)
    expect(deletion).to_have_attribute("data-closing", "true")
    expect(deletion).to_have_count(0)

    dialog = details(page, first)
    width, height = dialog.evaluate("(element) => [element.offsetWidth, element.offsetHeight]")
    assert 640 <= width <= 720 and height < 700, (width, height)
    priority = dialog.get_by_role("combobox", name="Приоритет")
    before = priority.evaluate("(element) => element.offsetHeight")
    dialog.get_by_role("button", name="Очистить срок").click()
    trigger = dialog.get_by_role("button", name="Срок выполнения Выбрать дату")
    trigger.click()
    calendar = dialog.get_by_role("dialog", name="Календарь")
    expect(calendar).to_be_visible()
    expect(calendar.locator('[aria-current="date"]')).to_be_focused()
    page.keyboard.press("ArrowRight")
    page.keyboard.press("Enter")
    expect(calendar).not_to_be_visible()
    assert before == priority.evaluate("(element) => element.offsetHeight")
    priority.focus()
    page.keyboard.press("Space")
    page.keyboard.press("Home")
    page.keyboard.press("Enter")
    expect(priority).to_have_text("Не задан")
    page.mouse.click(12, 100)
    guard = page.get_by_role("dialog", name="Закрыть без сохранения?")
    expect(guard).to_be_visible()
    guard.get_by_role("button", name="Продолжить редактирование").click()
    expect(priority).to_have_text("Не задан")
    page.mouse.click(12, 100)
    guard.get_by_role("button", name="Закрыть без сохранения", exact=True).click()
    expect(guard).not_to_be_visible()
    dialog = details(page, first)
    page.mouse.click(12, 100)
    expect(dialog).not_to_be_visible()


def run(browser, origin):
    desktop = browser.new_context(viewport={"width": 1440, "height": 900})
    credentials = register(desktop, origin)
    page = login(desktop, origin, credentials)
    workspace, columns = board(desktop, origin, "Визуальная проверка", "shared", ("К выполнению", "В работе"))
    payload = {"board_id": workspace["id"], "column_id": columns["К выполнению"]["id"]}
    task = api(desktop, origin, "POST", "/tasks", {"title": "Проверка анимации", "priority": "high",
        "due_date": "2028-05-14", "description": "Видно в режиме перетаскивания", **payload}, 201)
    api(desktop, origin, "POST", "/tasks", {"title": "Следующая карточка", **payload}, 201)
    board_url = f"{origin}/boards/{workspace['id']}"
    page.goto(board_url)
    desktop_checks(page, origin, workspace, task["placements"][0]["id"])
    desktop.close()

    mobile = browser.new_context(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True, reduced_motion="reduce")
    page = login(mobile, origin, credentials)
    page.goto(board_url)
    menu, _ = open_menu(page, "Следующая карточка")
    page.keyboard.press("Escape")
    expect(menu).not_to_be_visible()
    dialog = details(page, "Следующая карточка")
    box = dialog.bounding_box()
    assert box and box["width"] == 390 and box["height"] == 844
    dialog.get_by_role("button", name="Срок выполнения Выбрать дату").click()
    calendar = dialog.get_by_role("dialog", name="Календарь")
    expect(calendar).to_be_visible()
    page.keyboard.press("Escape")
    expect(calendar).not_to_be_visible()
    expect(dialog).to_be_visible()
    page.keyboard.press("Escape")
    expect(dialog).not_to_be_visible()
    mobile.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", required=True)
    options = parser.parse_args()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome")
        run(browser, options.origin.rstrip("/"))
        browser.close()
    print("UX regression passed at 1440x900 and 390x844.")
