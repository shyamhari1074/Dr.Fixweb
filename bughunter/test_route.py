from playwright.async_api import async_playwright
import asyncio

async def test():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        c = await b.new_context()
        await c.route("**/*", lambda r: r.continue_())
        print("OK")
        await b.close()

asyncio.run(test())