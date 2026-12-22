# SPDX-License-Identifier: GPL-2.0-or-later
"""For the page tests: files dropped on the page, as from a file manager."""
import base64

GIVE = """([name, data]) => { const transfer = new DataTransfer();
    transfer.items.add(new File([Uint8Array.from(atob(data), c => c.charCodeAt(0))], name)); return transfer; }"""


async def drop(page, path, answer=None):
    """Drops the file; answers the question that comes, if `answer` is given. Returns the questions asked."""
    asked = []

    async def on_dialog(dialog):
        asked.append(dialog.message)
        await (dialog.accept() if answer else dialog.dismiss())
    page.on("dialog", on_dialog)
    transfer = await page.evaluate_handle(GIVE, [path.name, base64.b64encode(path.read_bytes()).decode()])
    for kind in ("dragover", "drop"):
        await page.dispatch_event("body", kind, {"dataTransfer": transfer})
    await page.wait_for_timeout(1500)
    page.remove_listener("dialog", on_dialog)
    return asked
