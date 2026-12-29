"""Check personal API token management in settings through Caddy in Chrome."""

import argparse
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright

from boards_browser import csrf, login, register


def web_api(context, origin, method, path, data=None, status=200):
    response = context.request.fetch(f"{origin}/api/v1{path}", method=method, data=data, headers=csrf(origin))
    assert response.status == status, f"{method} {path}: HTTP {response.status}"
    return response.json() if status != 204 else None


def bearer_status(context, origin, method, path, token, data=None):
    headers = {"Authorization": f"Bearer {token}"}
    if method != "GET":
        headers.update(csrf(origin))
    response = context.request.fetch(f"{origin}/api/v1{path}", method=method, data=data, headers=headers)
    return response.status


def run(browser, origin):
    context = browser.new_context(viewport={"width": 1440, "height": 900},
                                  permissions=["clipboard-read", "clipboard-write"])
    credentials = register(context, origin)
    page = login(context, origin, credentials)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))

    page.goto(f"{origin}/settings")
    expect(page.get_by_text("Активный токен не создан.")).to_be_visible()
    expect(page.get_by_role("heading", name="Подключение ИИ-агентов")).to_be_visible()
    # 9. Agent guide reflects the actual origin and MCP path.
    expect(page.get_by_text(f"{origin}/mcp").first).to_be_visible()
    expect(page.get_by_text("codex mcp add", exact=False).first).to_be_visible()
    expect(page.get_by_text("claude mcp add-json", exact=False).first).to_be_visible()
    expect(page.get_by_text("TASKFLOW_MCP_TOKEN").first).to_be_visible()

    # 7. A network failure shows the error once and never resends the POST.
    posts = []

    def fail_first_post(route):
        if route.request.method == "POST":
            posts.append(1)
            route.abort("connectionreset")
            return
        route.continue_()

    page.route("**/api/v1/account/api-token", fail_first_post)
    page.get_by_role("button", name="Выпустить токен").click()
    expect(page.get_by_text("Не удалось связаться с сервером.", exact=False)).to_be_visible()
    assert len(posts) == 1, f"expected exactly one POST, got {len(posts)}"
    page.unroute("**/api/v1/account/api-token")

    # 1-2. Issue the token; the full value is shown once and copies.
    page.get_by_role("button", name="Выпустить токен").click()
    reveal = page.get_by_role("dialog", name="Токен создан")
    expect(reveal.get_by_text("после закрытия его нельзя посмотреть повторно", exact=False)).to_be_visible()
    token = reveal.locator(".token-value").inner_text()
    assert token, "token value is empty"
    copy_button = reveal.get_by_role("button", name="Скопировать токен")
    copy_button.click()
    # The accessible name is fixed by aria-label; success shows in the label text.
    expect(copy_button).to_be_disabled()
    expect(copy_button).to_contain_text("Скопировано")
    assert page.evaluate("navigator.clipboard.readText()") == token
    reveal.get_by_role("button", name="Готово").click()
    expect(page.locator(".token-value")).to_have_count(0)

    assert bearer_status(context, origin, "GET", "/boards", token) == 200

    # 3. After a reload the full value is never restored.
    page.reload()
    expect(page.get_by_text("Токен активен. Создан:", exact=False)).to_be_visible()
    expect(page.locator(".token-value")).to_have_count(0)

    # 6. Bearer is rejected for managing the token itself.
    assert bearer_status(context, origin, "POST", "/account/api-token", token) in (401, 403)
    assert bearer_status(context, origin, "DELETE", "/account/api-token", token) in (401, 403)

    # 4. Rotate: the old token stops working, the new one works.
    page.get_by_role("button", name="Перевыпустить").click()
    confirm = page.get_by_role("dialog", name="Перевыпустить токен?")
    confirm.get_by_role("button", name="Перевыпустить", exact=True).click()
    reveal = page.get_by_role("dialog", name="Токен перевыпущен")
    new_token = reveal.locator(".token-value").inner_text()
    assert new_token != token
    reveal.get_by_role("button", name="Готово").click()
    assert bearer_status(context, origin, "GET", "/boards", token) == 401
    assert bearer_status(context, origin, "GET", "/boards", new_token) == 200

    # 5. Revoke: the token stops working and the state is inactive again.
    page.get_by_role("button", name="Отозвать").click()
    confirm = page.get_by_role("dialog", name="Отозвать токен?")
    confirm.get_by_role("button", name="Отозвать токен", exact=True).click()
    expect(page.get_by_text("Активный токен не создан.")).to_be_visible()
    assert bearer_status(context, origin, "GET", "/boards", new_token) == 401
    expect(page.get_by_role("button", name="Выпустить токен")).to_be_visible()

    assert not errors, errors
    context.close()

    # 8. Mobile viewport keeps the settings usable.
    mobile = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
    mobile_page = login(mobile, origin, credentials)
    mobile_page.goto(f"{origin}/settings")
    expect(mobile_page.get_by_text("Активный токен не создан.")).to_be_visible()
    assert mobile_page.evaluate("document.documentElement.scrollWidth <= 390")
    mobile.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", required=True)
    args = parser.parse_args()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome")
        run(browser, args.origin.rstrip("/"))
        browser.close()
    print("Personal API token settings checks passed on desktop and mobile.")
