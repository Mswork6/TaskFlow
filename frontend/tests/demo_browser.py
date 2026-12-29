"""Exercise the populated demo through Caddy; restore the changed sample data."""

import argparse
import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path
from statistics import median
from time import perf_counter

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from playwright.sync_api import expect, sync_playwright

from boards_browser import column_order, grab_column, login
from tasks_browser import api, column, details, drag, placement


async def verify_mcp(origin, token, product, roadmap, task, marker):
    async with (
        httpx.AsyncClient(base_url=origin, headers={"Authorization": f"Bearer {token}"}) as wire,
        streamable_http_client(f"{origin}/mcp", http_client=wire) as (reader, writer, _),
        ClientSession(reader, writer) as session,
    ):
        await session.initialize()
        tools = await session.list_tools()
        assert len(tools.tools) == 7

        async def call(name, **arguments):
            result = await session.call_tool(name, arguments)
            assert not result.isError, f"Ошибка инструмента {name}"
            return result.structuredContent

        boards = (await call("list_boards"))["boards"]
        assert product in {board["id"] for board in boards}
        assert roadmap not in {board["id"] for board in boards}
        assert len((await call("list_columns", board_id=product))["columns"]) == 5
        response = await wire.get("/api/v1/tasks", params={"q": marker, "board_id": product, "limit": 100})
        response.raise_for_status()
        page = await call("search_tasks", q=marker, board_id=product, limit=100)
        assert page == response.json() and len(page["items"]) == 100 and page["has_more"]
        second = await call("search_tasks", q=marker, board_id=product, limit=100, offset=100)
        assert len(second["items"]) == 60 and not second["has_more"]
        result = await call("get_task", task_id=task)
        assert {item["board_id"] for item in result["placements"]} == {product}


def named(rows, name):
    return next(row for row in rows if row["name"] == name)


def run(browser, origin, namespace, password):
    def credentials(person):
        return {"email": f"demo-{namespace}-{person}@example.com", "password": password}

    with ExitStack() as cleanup:
        def open_session(person, **options):
            context = browser.new_context(**options)
            cleanup.callback(context.close)
            return context, login(context, origin, credentials(person))

        size = {"viewport": {"width": 1440, "height": 900}}
        owner, desktop = open_session("marina", **size)
        reader, concurrent = open_session("alex", **size)
        outsider, mobile = open_session("ivan", viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
        observer = browser.new_context()
        cleanup.callback(observer.close)
        api(observer, origin, "POST", "/auth/login", credentials("olga"))
        owner_boards = api(owner, origin, "GET", "/boards")
        product = named(owner_boards, f"Разработка продукта · демо {namespace}")["id"]
        roadmap = named(owner_boards, f"Роадмап · демо {namespace}")["id"]
        ivan_boards = api(outsider, origin, "GET", "/boards")
        personal = named(ivan_boards, f"Личные задачи · демо {namespace}")["id"]
        api(reader, origin, "GET", f"/boards/{personal}", status=404)
        api(outsider, origin, "GET", f"/boards/{product}", status=404)
        mobile.goto(f"{origin}/boards/{personal}")
        expect(mobile.locator("[data-placement-id]")).to_have_count(120)
        mobile.goto(f"{origin}/inbox")
        expect(mobile.locator(".inbox-row")).to_have_count(20)

        route = f"/boards/{product}"
        fetch_times = []
        render_times = []
        for _ in range(3):
            start = perf_counter()
            board = api(owner, origin, "GET", route)
            fetch_times.append((perf_counter() - start) * 1000)
            assert sum(len(lane["cards"]) for lane in board["columns"]) == 160
            start = perf_counter()
            desktop.goto(f"{origin}{route}")
            expect(desktop.locator("[data-placement-id]")).to_have_count(160)
            render_times.append((perf_counter() - start) * 1000)
        print(f"160 карточек: REST {median(fetch_times):.0f} мс, браузер {median(render_times):.0f} мс "
              f"(медианы трёх локальных измерений, открытие до 160 карточек).", flush=True)

        first = next(card for lane in board["columns"] for card in lane["cards"]
                     if card["task"]["title"].endswith(f"[{namespace}-P001]"))
        task = first["task_id"]
        title = first["task"]["title"]
        expect(desktop.get_by_role("button", name=f"Размещения задачи «{title}»: 2")).to_be_visible()
        other = placement(owner, origin, task, roadmap)
        original = next(lane for lane in board["columns"] if lane["id"] == first["column_id"])
        target = next(lane for lane in board["columns"] if abs(lane["position"] - original["position"]) == 1)
        restore = {"column_id": first["column_id"], "position": first["position"]}
        cleanup.callback(api, owner, origin, "PATCH", f"/placements/{first['id']}", restore)
        desktop.evaluate("""() => {
            window.demoFrames = [];
            window.demoTracking = true;
            let previous;
            function frame(time) {
                if (!window.demoTracking) return;
                if (previous !== undefined) window.demoFrames.push(time - previous);
                previous = time;
                requestAnimationFrame(frame);
            }
            requestAnimationFrame(frame);
        }""")
        with desktop.expect_response(lambda response: response.url.endswith(f"/placements/{first['id']}") and
                                     response.request.method == "PATCH") as moved:
            drag(desktop, title, column(desktop, target["name"]).locator(".column-card-area"))
        assert moved.value.ok
        expect(column(desktop, target["name"]).get_by_role("button", name=title, exact=True)).to_be_visible()
        expect(desktop.locator("[data-lifted-column]")).to_have_count(0)
        frames = desktop.evaluate("() => { window.demoTracking = false; return window.demoFrames; }")
        assert frames
        print(f"Перенос карточки: {len(frames)} кадров, медиана {median(frames):.1f} мс, максимум {max(frames):.1f} мс.", flush=True)
        assert placement(owner, origin, task, roadmap) == other

        first_lane, second_lane = board["columns"][:2]
        cleanup.callback(api, owner, origin, "PATCH", f"/columns/{first_lane['id']}", {"position": 0})
        with desktop.expect_response(lambda response: response.url.endswith(f"/columns/{first_lane['id']}") and
                                     response.request.method == "PATCH") as reordered:
            next_lane = column(desktop, second_lane["name"]).bounding_box()
            assert next_lane
            y = grab_column(desktop, first_lane["name"])
            desktop.mouse.move(next_lane["x"] + 24, y, steps=20)
            desktop.mouse.up()
        assert reordered.value.ok
        column_order(desktop, [second_lane["name"], first_lane["name"], *(lane["name"] for lane in board["columns"][2:])])

        concurrent.goto(f"{origin}/boards/{roadmap}")
        viewer = details(concurrent, title)
        editor = details(desktop, title)
        original_description = first["task"]["description"]
        note = "Демонстрация WebSocket: изменение общей задачи"
        cleanup.callback(api, owner, origin, "PATCH", f"/tasks/{task}", {"description": original_description})
        editor.get_by_label("Описание").fill(note)
        editor.get_by_role("button", name="Сохранить", exact=True).click()
        expect(editor.get_by_text("Изменения сохранены.")).to_be_visible()
        expect(viewer.get_by_label("Описание")).to_have_value(note)

        ivan_id = api(outsider, origin, "GET", "/auth/me")["id"]
        member_path = f"{route}/members/{ivan_id}"
        api(owner, origin, "POST", f"{route}/members", {"email": credentials("ivan")["email"]}, 201)
        try:
            mobile.goto(f"{origin}{route}")
            expect(mobile.locator("[data-placement-id]")).to_have_count(160)
        finally:
            api(owner, origin, "DELETE", member_path, status=204)
        expect(mobile).to_have_url(f"{origin}/inbox")
        api(outsider, origin, "GET", route, status=404)

        token_path = "/account/api-token"
        assert not api(observer, origin, "GET", token_path)["active"], "Для проверки нужен демо-аккаунт Olga без токена"
        token = api(observer, origin, "POST", token_path, status=201)["token"]
        cleanup.callback(api, observer, origin, "DELETE", token_path, status=204)
        def call_mcp():
            asyncio.run(verify_mcp(origin, token, product, roadmap, task, f"[{namespace}-"))

        with ThreadPoolExecutor(max_workers=1) as worker:
            worker.submit(call_mcp).result()
        print("Проверены REST и MCP через Caddy, права доступа, входящие и WebSocket между аккаунтами.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", default="http://127.0.0.1:8080")
    parser.add_argument("--namespace", default="showcase")
    parser.add_argument("--password-file", required=True, type=Path)
    args = parser.parse_args()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome")
        run(browser, args.origin.rstrip("/"), args.namespace, args.password_file.read_text(encoding="utf-8-sig").rstrip("\r\n"))
        browser.close()
