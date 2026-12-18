"""Browser end-to-end tests (Playwright + headless Chromium).

Prereqs: backend deps installed, `npm install` done in frontend/, `pip install playwright` (chromium available).
Start the servers first (see README "End-to-end browser tests"), then:  python e2e/run_e2e.py
"""
import json, re, sys, time
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

BASE = "http://localhost:5173"
SHOTS = Path(__file__).parent / "screenshots"
SHOTS.mkdir(exist_ok=True)
results: list[tuple[str, bool, str]] = []


def check(name, cond, detail=""):
    results.append((name, bool(cond), detail))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail and not cond else ""))


def finished(page):
    return page.locator(".answer, .error-card").count()


def ask(page, text, total):
    page.fill(".composer textarea", text)
    page.keyboard.press("Enter")
    page.wait_for_function("n => document.querySelectorAll('.answer, .error-card').length >= n", arg=total, timeout=25000)


def run():
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(viewport={"width": 1280, "height": 820}, permissions=["clipboard-read", "clipboard-write"])
        page = ctx.new_page()
        console_errors, page_errors, requests, failed = [], [], [], []
        page.on("console", lambda m: m.type == "error" and console_errors.append(m.text))
        page.on("pageerror", lambda e: page_errors.append(str(e)))
        page.on("request", lambda r: r.method == "POST" and requests.append(json.loads(r.post_data or "{}")))
        page.on("requestfailed", lambda r: failed.append(r.url))

        page.goto(BASE)
        page.wait_for_selector(".welcome")
        expect(page.locator(".status.ok")).to_be_visible(timeout=15000)
        check("status pill shows Connected", "Connected" in page.locator(".status").inner_text())
        check("six suggested questions", page.locator(".suggestions button").count() == 6)
        check("disclaimer visible", "not legal advice" in page.locator(".composer-foot").inner_text().lower())
        page.screenshot(path=str(SHOTS / "01_desktop_welcome.png"))

        # ---- 1. grounded answer with citations, table, list, quote
        page.locator(".suggestions button").first.click()
        check("loading indicator shown while waiting", page.locator(".typing").is_visible())
        page.wait_for_selector(".msg.assistant .answer", timeout=20000)
        ans = page.locator(".answer").first
        text = ans.inner_text()
        check("grounded banner shown", "Based on the passages" in text)
        check("heading rendered", ans.locator("h2").count() == 1)
        check("ordered list rendered", ans.locator(".msg-text ol li").count() == 2)
        check("table rendered with header row", ans.locator("table th").count() == 2 and ans.locator("table td").count() >= 4)
        check("blockquote rendered", ans.locator("blockquote").count() == 1)
        check("bold rendered as <strong>", ans.locator("strong").count() >= 2)
        check("inline code rendered", ans.locator(".msg-text code").count() == 1)
        check("no literal markdown/entity junk", not re.search(r"&#x|\*\*|\\\*|&nbsp;", text), text[:200])
        check("citation buttons rendered", ans.locator("button.cite").count() >= 2)
        check("invented [S9] marker removed by backend", "[S9]" not in text)
        check("unverified Section 999 flagged", "Section 999" in ans.locator(".banner.warn").last.inner_text())
        src = ans.locator(".sources li").first
        check("source card names Act, section and page", re.search(r"BNSS · Section 173.*PDF pages? 69", src.inner_text(), re.S) is not None, src.inner_text()[:120])
        check("source card shows as-on date", "6th October, 2025" in src.inner_text())
        ans.locator("button.cite").first.click()
        page.wait_for_selector(".passage")
        check("clicking citation opens the real statute passage", "cognizable offence" in page.locator(".passage").first.inner_text())
        page.screenshot(path=str(SHOTS / "02_desktop_answer.png"), full_page=False)
        ans.get_by_role("button", name="Copy").click()
        clip = page.evaluate("navigator.clipboard.readText()")
        check("copy puts answer + sources on the clipboard", "First step" in clip and "Sources:" in clip and "Section 173" in clip, clip[:100])
        check("copy button gives feedback", "Copied" in ans.locator(".actions").inner_text())

        # ---- 2. follow-up carries history
        ask(page, "and who can file it?", 2)
        chat_calls = [r for r in requests if "message" in r]
        last = chat_calls[-1]
        check("follow-up sends prior turns as history", len(last["history"]) == 2 and last["history"][0]["role"] == "user", str(last)[:200])
        check("history is trimmed to the server limit", all(len(h["content"]) <= 1500 for h in last["history"]))

        # ---- 3. out-of-scope question is not presented as grounded
        ask(page, "What is the best pizza recipe?", 3)
        a3 = page.locator(".answer").nth(2)
        check("out-of-scope shows 'no relevant passage' banner", "No relevant passage" in a3.inner_text())
        check("out-of-scope shows no Sources", a3.locator(".sources").count() == 0)

        # ---- 4. emergency
        ask(page, "My husband is beating me, what can I do?", 4)
        check("urgent message shows 112 and helplines", "112" in page.locator(".emergency").inner_text())

        # ---- 5. error state + retry
        ask(page, "simulate-error please", 5)
        check("backend failure shows friendly error (no raw JSON/stack)", "temporarily unreachable" in page.locator(".error-card").inner_text() and "{" not in page.locator(".error-card").inner_text())
        check("retry button offered", page.locator(".error-card .retry").count() == 1)
        before = len([r for r in requests if "message" in r])
        page.locator(".error-card .retry").click()
        page.wait_for_function("n => document.querySelectorAll('.error-card').length >= 1 && !document.querySelector('.typing')", arg=1, timeout=25000)
        after = [r for r in requests if "message" in r]
        check("retry re-sends once, history has no duplicate of the failed question",
              len(after) == before + 1 and sum(1 for h in after[-1]["history"] if h["content"] == "simulate-error please") == 0, str(after[-1])[:160])
        page.screenshot(path=str(SHOTS / "03_desktop_error.png"))

        # ---- 6. empty / whitespace / long input
        send = page.locator("button.send")
        page.fill(".composer textarea", "   ")
        check("send disabled for whitespace-only input", send.is_disabled())
        page.fill(".composer textarea", "a" * 1800)
        check("character counter appears near the limit", "characters left" in page.locator(".composer-foot").inner_text())
        page.fill(".composer textarea", "")

        # ---- 7. Shift+Enter inserts newline, does not send
        n = len([r for r in requests if "message" in r])
        page.fill(".composer textarea", "line one")
        page.keyboard.press("Shift+Enter")
        page.keyboard.type("line two")
        check("Shift+Enter makes a new line without sending", "\n" in page.input_value(".composer textarea") and len([r for r in requests if "message" in r]) == n)
        page.fill(".composer textarea", "")

        # ---- 8. history persists across reload; delete works
        titles_before = page.locator(".hist-item").count()
        page.reload(); page.wait_for_selector(".welcome")
        check("conversation history survives a page reload", page.locator(".hist-item").count() == titles_before >= 1)
        page.locator(".hist-open").first.click()
        page.wait_for_selector(".msg.assistant")
        check("opening a saved conversation restores its messages", page.locator(".msg").count() >= 4)
        page.locator(".hist-item .del").first.click(force=True)
        check("deleting a conversation removes it", page.locator(".hist-item").count() == titles_before - 1)

        # ---- 9. Tamil
        page.get_by_role("button", name="தமிழ்").click()
        check("UI switches to Tamil", "இந்தியச் சட்டங்களை" in page.locator(".welcome h1").inner_text())
        check("html lang attribute follows language", page.evaluate("document.documentElement.lang") == "ta")
        page.screenshot(path=str(SHOTS / "04_desktop_tamil_welcome.png"))
        page.locator(".suggestions button").first.click()
        page.wait_for_selector(".answer", timeout=25000)
        sent = [r for r in requests if "message" in r][-1]
        check("Tamil mode sends language=ta and an English search question", sent["language"] == "ta" and re.search(r"[a-zA-Z]{4}", sent["message"]) and not re.search(r"[\u0B80-\u0BFF]", sent["message"]), str(sent)[:150])
        check("user bubble shows the Tamil text", re.search(r"[\u0B80-\u0BFF]", page.locator(".bubble").last.inner_text()) is not None)
        check("Tamil answer rendered with Tamil banner", "மூலங்கள்" in page.locator(".answer").last.inner_text())
        page.screenshot(path=str(SHOTS / "05_desktop_tamil_answer.png"))
        # typing Tamil script itself triggers the rewrite path
        ask(page, "கைது செய்யப்பட்டவரின் உரிமைகள் என்ன?", 2)
        check("Tamil-script question is accepted and answered", page.locator(".answer").count() == 2 and page.locator(".error-card").count() == 0)
        page.get_by_role("button", name="English").click()

        # ---- 10. help modal
        page.get_by_role("button", name="Help & resources").click()
        page.wait_for_selector(".modal")
        check("help modal lists helplines and official links", "112" in page.locator(".modal").inner_text() and "India Code" in page.locator(".modal").inner_text())
        page.keyboard.press("Escape")
        check("Escape closes the modal", page.locator(".modal").count() == 0)

        # ---- 11. accessibility basics
        check("chat log is an aria-live region", page.locator('[role="log"][aria-live="polite"]').count() == 1)
        unlabeled = page.evaluate("[...document.querySelectorAll('button')].filter(b=>!b.innerText.trim() && !b.getAttribute('aria-label')).length")
        check("every icon-only button has an accessible name", unlabeled == 0, str(unlabeled))
        check("textarea has a label", bool(page.locator(".composer textarea").get_attribute("aria-label")))

        # ---- 12. console cleanliness (Google Fonts are unreachable in the sandbox; ignore those only)
        real_console = [e for e in console_errors if "fonts.g" not in e and "Failed to load resource" not in e]
        font_only = [u for u in failed if "fonts.g" not in u]
        check("no uncaught page errors", not page_errors, str(page_errors)[:200])
        check("no console errors (excluding blocked web-fonts)", not real_console, str(real_console)[:200])
        check("no failed network requests other than web-fonts", not font_only, str(font_only)[:200])
        ctx.close()

        # ---------------- mobile ----------------
        m = browser.new_context(viewport={"width": 375, "height": 667}, device_scale_factor=2, is_mobile=True, has_touch=True)
        mp = m.new_page()
        merrs = []
        mp.on("pageerror", lambda e: merrs.append(str(e)))
        mp.goto(BASE); mp.wait_for_selector(".welcome")
        check("[mobile] sidebar is hidden at first load", not mp.locator(".sidebar").bounding_box() or mp.locator(".sidebar").bounding_box()["x"] < -100)
        check("[mobile] welcome + suggestions visible without sidebar covering", mp.locator(".suggestions button").first.is_visible())
        mp.screenshot(path=str(SHOTS / "06_mobile_welcome.png"))
        mp.locator(".suggestions button").first.tap()
        mp.wait_for_selector(".msg.assistant .answer", timeout=20000)
        sw = mp.evaluate("[document.documentElement.scrollWidth, window.innerWidth]")
        check("[mobile] no horizontal page scroll", sw[0] <= sw[1], str(sw))
        tb = mp.locator(".table-wrap")
        check("[mobile] wide table scrolls inside its own container", tb.count() == 1 and mp.evaluate("(()=>{const e=document.querySelector('.table-wrap');return getComputedStyle(e).overflowX})()") == "auto")
        cb = mp.locator(".composer").bounding_box()
        check("[mobile] composer is inside the viewport", cb and cb["y"] + cb["height"] <= 667 and cb["y"] > 300, str(cb))
        sb = mp.locator("button.send").bounding_box()
        check("[mobile] send button is a comfortable touch target (>=40px)", sb["width"] >= 40 and sb["height"] >= 40, str(sb))
        mp.screenshot(path=str(SHOTS / "07_mobile_answer.png"))
        mp.get_by_role("button", name="Open menu").tap()
        mp.wait_for_timeout(400)
        check("[mobile] hamburger opens the drawer", mp.locator(".sidebar").bounding_box()["x"] >= 0)
        mp.screenshot(path=str(SHOTS / "08_mobile_drawer.png"))
        mp.locator(".scrim").tap(position={"x": 360, "y": 300})
        mp.wait_for_timeout(400)
        check("[mobile] tapping outside closes the drawer", mp.locator(".sidebar").bounding_box()["x"] < -100)
        check("[mobile] no page errors", not merrs, str(merrs))
        browser.close()

    passed = sum(1 for _, ok, _ in results if ok)
    print(f"\n{passed}/{len(results)} browser checks passed")
    Path(__file__).with_name("e2e_results.json").write_text(json.dumps([{"check": n, "pass": ok} for n, ok, _ in results], indent=2))
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(run())
