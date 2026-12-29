"""Exercise the board UI through Caddy in Chrome against an isolated test database."""

import argparse
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright


def register(context, origin):
    credentials = {"email": f"board-{uuid4().hex[:16]}@example.com", "password": uuid4().hex}
    response = context.request.post(
        f"{origin}/api/v1/auth/register", data=credentials, headers=csrf(origin)
    )
    assert response.status == 201
    return credentials


def csrf(origin):
    return {"Origin": origin, "X-Requested-With": "XMLHttpRequest"}


def login(context, origin, credentials):
    page = context.new_page()
    page.goto(f"{origin}/login")
    page.get_by_label("Email", exact=True).fill(credentials["email"])
    page.get_by_label("Пароль", exact=True).fill(credentials["password"])
    page.get_by_role("button", name="Войти", exact=True).click()
    expect(page).to_have_url(f"{origin}/inbox")
    return page


def create_board(page, name, shared=False):
    page.get_by_role("button", name="Создать доску", exact=True).click()
    dialog = page.get_by_role("dialog", name="Создать доску")
    dialog.get_by_label("Название").fill(name)
    if shared:
        dialog.get_by_role("radio", name="Общая").check()
    dialog.get_by_role("button", name="Создать", exact=True).click()
    expect(page.get_by_role("heading", name=name, exact=True, level=1)).to_be_visible()
    return page.url


def create_column(page, name):
    page.get_by_role("button", name="Добавить колонку").click()
    # The inbox panel also exposes a name field; scope to the column form.
    field = page.locator(".column-add").get_by_label("Название")
    field.fill(name)
    page.get_by_role("button", name="Добавить", exact=True).click()
    expect(page.get_by_role("heading", name=name, exact=True, level=2)).to_be_visible()
    # The sequential form stays open; close it for the following steps.
    field.press("Escape")
    expect(page.get_by_role("button", name="Добавить колонку")).to_be_visible()


def rename(page, menu, command, name):
    page.get_by_role("button", name=menu, exact=True).click()
    page.get_by_role("menuitem", name=command, exact=True).click()
    dialog = page.get_by_role("dialog", name=command)
    dialog.get_by_label("Название").fill(name)
    dialog.get_by_role("button", name="Сохранить").click()
    expect(dialog).not_to_be_visible()


def column_order(page, names):
    region = page.get_by_role("region", name="Колонки доски")
    expect(region.get_by_role("heading", level=2)).to_have_text(names)


def grab_column(page, name):
    handle = page.get_by_role("button", name=f"Переместить колонку «{name}»")
    expect(handle).to_have_attribute("aria-disabled", "false")
    source_box = handle.bounding_box()
    assert source_box
    x = source_box["x"] + source_box["width"] / 2
    y = source_box["y"] + source_box["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 8, y)
    return y


def drag_column(page, name, target, *, card=None):
    destination = page.get_by_role("region", name=target, exact=True)
    target_box = destination.bounding_box()
    assert target_box
    y = grab_column(page, name)
    preview = page.locator("[data-lifted-column]")
    expect(preview.locator("h2")).to_have_text(name)
    if card:
        expect(preview.get_by_text(card, exact=True)).to_be_visible()
    first = preview.bounding_box()
    page.mouse.move(target_box["x"] + target_box["width"] * 0.85, y, steps=20)
    last = preview.bounding_box()
    assert first and last and abs(last["x"] - first["x"]) > 30
    if card:
        page.evaluate("""name => {
            const original = Array.from(document.querySelectorAll('[data-column-id]'))
                .find(column => column.getAttribute('aria-label') === name);
            window.columnHandoff = new Promise(resolve => {
                let missing = 0;
                let frames = 0;
                function sample() {
                    if (getComputedStyle(original).opacity !== '0') return resolve({missing, frames});
                    const painted = Array.from(document.querySelectorAll('[data-lifted-column] .board-column'))
                        .some(column => column.getBoundingClientRect().width > 0);
                    if (!painted) missing++;
                    frames++;
                    requestAnimationFrame(sample);
                }
                requestAnimationFrame(sample);
            });
        }""", name)
    page.mouse.up()
    if card:
        page.wait_for_function("!document.querySelector('[data-lifted-column]')")
        handoff = page.evaluate("window.columnHandoff")
        assert handoff["frames"] > 0 and handoff["missing"] == 0, handoff


def keyboard_move(page, name, direction, target):
    grip = page.get_by_role("button", name=f"Переместить колонку «{name}»")
    expect(grip).to_have_attribute("aria-disabled", "false")
    grip.press("Space")
    expect(grip).to_have_attribute("aria-pressed", "true")
    # The keyboard sensor attaches its document listener after drag activation.
    page.evaluate("new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
    grip.press(direction)
    expect(page.get_by_role("region", name=target, exact=True)).to_have_attribute("data-drop-target", "true")
    grip.press("Space")


def check_column_drag(page, context, origin, board_url):
    board_api = f"{origin}/api/v1/boards/{board_url.rsplit('/', 1)[-1]}"
    board = context.request.get(board_api).json()
    plan = next(column for column in board["columns"] if column["name"] == "План")
    for number in range(24):
        result = context.request.post(f"{origin}/api/v1/tasks", headers=csrf(origin), data={
            "title": f"Карточка {number + 1}", "board_id": board["id"], "column_id": plan["id"],
        })
        assert result.status == 201
    page.reload()
    column_order(page, ["План", "Проверка", "Готово"])
    columns = page.get_by_role("region", name="Колонки доски")
    column_api = f"{origin}/api/v1/columns/{plan['id']}"
    held = []
    page.route(column_api, lambda route: held.append(route))
    drag_column(page, "План", "Готово", card="Карточка 1")
    column_order(page, ["Проверка", "Готово", "План"])
    expect(columns.locator('[data-dragging="true"]')).to_have_count(0)
    expect(page.get_by_role("status").filter(has_text="Сохраняем порядок колонок")).to_be_visible()
    assert len(held) == 1
    assert held[0].request.post_data_json == {"position": 2}
    held[0].fulfill(status=409, json={"code": "column_position_out_of_range"})
    column_order(page, ["План", "Проверка", "Готово"])
    expect(page.get_by_role("alert")).to_contain_text("Порядок колонок изменился")
    assert len(held) == 1
    page.unroute(column_api)

    drag_column(page, "План", "Готово", card="Карточка 1")
    column_order(page, ["Проверка", "Готово", "План"])
    expect(page.get_by_role("button", name="Переместить колонку «План»")).to_have_attribute("aria-disabled", "false")
    for name in ("Позже", "Следом", "Архив", "Идеи"):
        create_column(page, name)
    columns.evaluate("region => region.scrollLeft = 0")
    right = columns.bounding_box()
    assert right
    y = grab_column(page, "Проверка")
    page.mouse.move(right["x"] + right["width"] - 8, y, steps=20)
    page.wait_for_function("document.querySelector('.column-scroll').scrollLeft > 100")
    expect(page.locator("[data-lifted-column] h2")).to_have_text("Проверка")
    page.keyboard.press("Escape")
    page.mouse.up()
    expect(page.locator("[data-lifted-column]")).to_have_count(0)
    column_order(page, ["Проверка", "Готово", "План", "Позже", "Следом", "Архив", "Идеи"])
    page.reload()
    column_order(page, ["Проверка", "Готово", "План", "Позже", "Следом", "Архив", "Идеи"])
    for name in ("Позже", "Следом", "Архив", "Идеи"):
        column = next(item for item in context.request.get(board_api).json()["columns"] if item["name"] == name)
        assert context.request.delete(f"{origin}/api/v1/columns/{column['id']}?confirm=true", headers=csrf(origin)).ok
    page.reload()
    column_order(page, ["Проверка", "Готово", "План"])


def add_member(page, email):
    dialog = page.get_by_role("dialog")
    dialog.get_by_label("Email участника").fill(email)
    dialog.get_by_role("button", name="Пригласить", exact=True).click()


def check_background_refresh(page, origin, board_url):
    page.get_by_role("button", name="Действия колонки «Проверка»", exact=True).click()
    page.get_by_role("menuitem", name="Переименовать", exact=True).click()
    dialog = page.get_by_role("dialog", name="Переименовать колонку")
    draft = dialog.get_by_label("Название")
    draft.fill("Несохранённое название")
    board_api = f"{origin}/api/v1/boards/{board_url.rsplit('/', 1)[-1]}"

    def server_unavailable(route):
        route.fulfill(status=503, json={"code": "unavailable", "message": "Test outage"})

    page.bring_to_front()
    for fail in (lambda route: route.abort("connectionreset"), server_unavailable):
        page.route(board_api, fail)
        page.evaluate("window.dispatchEvent(new Event('visibilitychange'))")
        expect(dialog.get_by_role("alert")).to_contain_text("Показаны последние загруженные данные.")
        expect(draft).to_have_value("Несохранённое название")
        expect(page.locator(".workspace-header h1")).to_have_text("Рабочий спринт")
        expect(page.locator(".board-column h2")).to_have_text(["Проверка", "План", "Готово"])
        expect(page).to_have_url(board_url)

        page.unroute(board_api, fail)
        with page.expect_response(lambda response: response.url == board_api and response.ok):
            dialog.get_by_role("button", name="Повторить загрузку").click()
        expect(dialog.get_by_role("alert")).to_have_count(0)
        expect(draft).to_have_value("Несохранённое название")

    dialog.get_by_role("button", name="Отмена").click()
    page.get_by_role("dialog", name="Закрыть без сохранения?").get_by_role(
        "button", name="Закрыть без сохранения", exact=True
    ).click()
    column_order(page, ["Проверка", "План", "Готово"])


def check_unconfirmed_creation(page, origin):
    board_api = f"{origin}/api/v1/boards"
    name = "Доска с потерянным ответом"
    created = []

    def lose_post_response(route):
        if route.request.method != "POST":
            route.continue_()
            return
        response = route.fetch()
        assert response.status == 201
        created.append(response.json()["id"])
        route.abort("connectionreset")

    page.route(board_api, lose_post_response)
    page.get_by_role("button", name="Создать доску", exact=True).click()
    dialog = page.get_by_role("dialog", name="Создать доску")
    dialog.get_by_label("Название").fill(name)
    dialog.get_by_role("radio", name="Общая").check()
    with page.expect_response(lambda response: (
        response.url == board_api and response.request.method == "GET" and response.ok
    )):
        dialog.get_by_role("button", name="Создать", exact=True).click()
    expect(dialog.get_by_role("alert")).to_contain_text("Проверьте список досок перед повторной отправкой.")
    expect(dialog.get_by_role("status")).to_contain_text(f"В списке есть доска «{name}»")
    expect(dialog.get_by_label("Название")).to_have_value(name)
    expect(dialog.get_by_role("radio", name="Общая")).to_be_checked()
    with page.expect_response(lambda response: (
        response.url == board_api and response.request.method == "GET" and response.ok
    )):
        dialog.get_by_role("button", name="Обновить список досок").click()
    assert len(created) == 1

    dialog.get_by_role("button", name="Отмена").click()
    page.get_by_role("dialog", name="Закрыть без сохранения?").get_by_role(
        "button", name="Закрыть без сохранения", exact=True
    ).click()
    expect(page.get_by_role("link", name=name, exact=True)).to_have_attribute("href", f"/boards/{created[0]}")
    page.unroute(board_api, lose_post_response)


def scenario(browser, origin):
    owner_context = browser.new_context(viewport={"width": 1440, "height": 900})
    member_context = browser.new_context(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True)
    owner_credentials = register(owner_context, origin)
    member_credentials = register(member_context, origin)
    owner = login(owner_context, origin, owner_credentials)
    member = login(member_context, origin, member_credentials)
    page_errors = []
    owner.on("pageerror", lambda error: page_errors.append(str(error)))
    member.on("pageerror", lambda error: page_errors.append(str(error)))

    check_unconfirmed_creation(owner, origin)
    shared_url = create_board(owner, "Роадмап", shared=True)
    shared_nav = owner.locator(".nav-group").filter(has=owner.get_by_role("heading", name="Общие доски"))
    expect(shared_nav.get_by_role("link", name="Роадмап")).to_be_visible()
    board_url = create_board(owner, "Спринт")
    personal_nav = owner.locator(".nav-group").filter(has=owner.get_by_role("heading", name="Личные доски"))
    expect(personal_nav.get_by_role("link", name="Спринт")).to_be_visible()
    expect(owner.get_by_text("На доске пока нет колонок.")).to_be_visible()
    member.goto(board_url)
    expect(member).to_have_url(f"{origin}/inbox")
    expect(member.get_by_text("Доска больше недоступна.")).to_be_visible()

    rename(owner, "Действия доски", "Переименовать доску", "Рабочий спринт")
    expect(owner.get_by_role("heading", name="Рабочий спринт", level=1)).to_be_visible()
    expect(personal_nav.get_by_role("link", name="Рабочий спринт")).to_be_visible()
    for name in ("План", "В работе", "Готово"):
        create_column(owner, name)
    rename(owner, "Действия колонки «В работе»", "Переименовать", "Проверка")
    column_order(owner, ["План", "Проверка", "Готово"])
    check_column_drag(owner, owner_context, origin, board_url)
    owner.get_by_role("button", name="Действия колонки «План»", exact=True).click()
    owner.get_by_role("menuitem", name="Переместить влево").click()
    column_order(owner, ["Проверка", "План", "Готово"])
    keyboard_move(owner, "План", "ArrowLeft", "Проверка")
    column_order(owner, ["План", "Проверка", "Готово"])
    keyboard_move(owner, "План", "ArrowRight", "Проверка")
    column_order(owner, ["Проверка", "План", "Готово"])
    owner.reload()
    column_order(owner, ["Проверка", "План", "Готово"])
    check_background_refresh(owner, origin, board_url)

    owner.get_by_role("button", name="Пригласить участника").click()
    add_member(owner, f"missing-{uuid4().hex}@example.com")
    expect(owner.get_by_text("Пользователь с таким email не зарегистрирован.")).to_be_visible()
    add_member(owner, member_credentials["email"])
    share = owner.get_by_role("dialog", name="Сделать доску общей?")
    expect(share).to_be_visible()
    share.get_by_role("button", name="Отмена").click()
    expect(personal_nav.get_by_role("link", name="Рабочий спринт")).to_have_count(1)
    member.goto(board_url)
    expect(member).to_have_url(f"{origin}/inbox")
    add_member(owner, member_credentials["email"])
    share.get_by_role("button", name="Сделать общей и пригласить").click()
    expect(shared_nav.get_by_role("link", name="Рабочий спринт")).to_have_count(1)
    expect(owner.get_by_role("list", name="Состав доски")).to_contain_text(member_credentials["email"])
    add_member(owner, member_credentials["email"])
    expect(owner.get_by_text("У пользователя уже есть доступ к доске.")).to_be_visible()

    member.bring_to_front()
    member.evaluate("window.dispatchEvent(new Event('visibilitychange'))")
    member.get_by_role("button", name="Открыть меню").click()
    member.get_by_role("navigation", name="Мобильная навигация").get_by_role("link", name="Рабочий спринт").click()
    expect(member).to_have_url(board_url)
    column_order(member, ["Проверка", "План", "Готово"])
    region = member.get_by_role("region", name="Колонки доски")
    assert region.evaluate("(element) => element.scrollWidth > element.clientWidth")
    assert member.evaluate("document.documentElement.scrollWidth === innerWidth")
    assert 270 <= member.get_by_role("region", name="Проверка", exact=True).bounding_box()["width"] < 390
    member.get_by_role("button", name="Открыть меню").click()
    nav = member.get_by_role("navigation", name="Мобильная навигация")
    expect(nav.get_by_role("link", name="Рабочий спринт")).to_be_visible()
    member.keyboard.press("Escape")
    member.get_by_role("button", name="Участники").click()
    expect(member.get_by_role("list", name="Состав доски")).to_contain_text(owner_credentials["email"])
    expect(member.get_by_role("button", name="Пригласить", exact=True)).to_have_count(0)
    expect(member.get_by_role("button", name="Исключить", exact=False)).to_have_count(0)
    member.keyboard.press("Escape")
    member.get_by_role("button", name="Действия доски", exact=True).click()
    expect(member.get_by_role("menuitem", name="Покинуть доску")).to_be_visible()
    expect(member.get_by_role("menuitem", name="Переименовать доску")).to_have_count(0)
    expect(member.get_by_role("menuitem", name="Удалить доску")).to_have_count(0)
    member.keyboard.press("Escape")
    create_column(member, "Колонка участника")
    member.get_by_role("button", name="Действия колонки «Колонка участника»", exact=True).click()
    member.get_by_role("menuitem", name="Удалить колонку", exact=True).click()
    deletion = member.get_by_role("dialog", name="Удалить колонку?")
    expect(deletion.get_by_text("Задачи без оставшихся размещений", exact=False)).to_be_visible()
    deletion.get_by_role("button", name="Отмена").click()
    expect(member.get_by_role("heading", name="Колонка участника")).to_be_visible()
    member.get_by_role("button", name="Действия колонки «Колонка участника»", exact=True).click()
    member.get_by_role("menuitem", name="Удалить колонку", exact=True).click()
    deletion.get_by_role("button", name="Удалить колонку").click()
    expect(member.get_by_role("heading", name="Колонка участника")).to_have_count(0)

    member.get_by_role("button", name="Действия колонки «Проверка»", exact=True).click()
    member.get_by_role("menuitem", name="Переименовать", exact=True).click()
    lost_form = member.get_by_role("dialog", name="Переименовать колонку")
    lost_form.get_by_label("Название").fill("Черновик участника")
    owner.get_by_role("button", name=f"Исключить {member_credentials['email']}", exact=True).click()
    owner.get_by_role("dialog", name="Исключить участника?").get_by_role("button", name="Исключить").click()
    expect(owner.get_by_text("исключён.", exact=False)).to_be_visible()
    member.bring_to_front()
    member.evaluate("window.dispatchEvent(new Event('visibilitychange'))")
    expect(member).to_have_url(f"{origin}/inbox")
    expect(lost_form).to_have_count(0)
    add_member(owner, member_credentials["email"])
    expect(owner.get_by_role("list", name="Состав доски")).to_contain_text(member_credentials["email"])
    member.goto(board_url)
    expect(member.get_by_role("heading", name="Рабочий спринт", level=1)).to_be_visible()
    member.get_by_role("button", name="Действия доски", exact=True).click()
    member.get_by_role("menuitem", name="Покинуть доску").click()
    member.get_by_role("dialog", name="Покинуть доску?").get_by_role("button", name="Покинуть доску").click()
    expect(member).to_have_url(f"{origin}/inbox")
    member.goto(board_url)
    expect(member).to_have_url(f"{origin}/inbox")
    owner.keyboard.press("Escape")

    id = board_url.rsplit("/", 1)[-1]
    api_url = f"{origin}/api/v1/boards/{id}"
    owner.route(api_url, lambda route: route.abort())
    owner.reload()
    expect(owner.get_by_role("alert").filter(has_text="загрузить доску")).to_be_visible()
    expect(owner).to_have_url(board_url)
    owner.unroute(api_url)
    owner.get_by_role("button", name="Повторить").click()
    expect(owner.get_by_role("heading", name="Рабочий спринт", level=1)).to_be_visible()
    owner.get_by_role("button", name="Действия доски", exact=True).click()
    owner.get_by_role("menuitem", name="Удалить доску", exact=True).click()
    delete = owner.get_by_role("dialog", name="Удалить доску?")
    expect(delete.get_by_text("Задачи без оставшихся размещений", exact=False)).to_be_visible()
    delete.get_by_role("button", name="Отмена").click()
    expect(owner).to_have_url(board_url)
    owner.get_by_role("button", name="Действия доски", exact=True).click()
    owner.get_by_role("menuitem", name="Удалить доску", exact=True).click()
    delete.get_by_role("button", name="Удалить доску").click()
    expect(owner).to_have_url(f"{origin}/inbox")
    expect(shared_nav.get_by_role("link", name="Рабочий спринт")).to_have_count(0)

    owner.goto(shared_url)
    expect(owner.get_by_role("heading", name="Роадмап", level=1)).to_be_visible()
    owner.get_by_role("button", name="Добавить колонку").click()
    owner.locator(".column-add").get_by_label("Название").fill("Просроченная сессия")
    owner_context.clear_cookies()
    with owner.expect_response(lambda response: response.url.endswith("/columns") and response.status == 401):
        owner.get_by_role("button", name="Добавить", exact=True).click()
    expect(owner).to_have_url(f"{origin}/login")
    expect(owner.get_by_text("Сессия истекла. Войдите снова.")).to_be_visible()

    owner = login(owner_context, origin, owner_credentials)
    owner.goto(shared_url)
    expect(owner.get_by_role("heading", name="Роадмап", level=1)).to_be_visible()
    owner_context.clear_cookies()
    with owner.expect_response(lambda response: response.url.endswith("/members") and response.status == 401):
        owner.get_by_role("button", name="Участники", exact=True).click()
    expect(owner).to_have_url(f"{origin}/login")
    expect(owner.get_by_text("Сессия истекла. Войдите снова.")).to_be_visible()

    member.get_by_role("button", name="Открыть меню").click()
    member.get_by_role("link", name="Настройки аккаунта").click()
    member.get_by_role("button", name="Выйти из аккаунта").click()
    expect(member).to_have_url(f"{origin}/login")
    assert not page_errors, page_errors
    owner_context.close()
    member_context.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", required=True, help="Caddy URL for the isolated test database")
    options = parser.parse_args()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome")
        scenario(browser, options.origin.rstrip("/"))
        browser.close()
    print("Browser checks passed for desktop owner and mobile member.")
