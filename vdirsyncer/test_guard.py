import asyncio
from contextlib import nullcontext
from types import SimpleNamespace as NS
import guard

owner = "owner@example.org"
mine = "ORGANIZER:mailto:OWNER@example.org"
other = 'ORGANIZER;CN="A:B":mailto:guest@exam\r\n ple.org'
plain = "BEGIN:VEVENT\r\nEND:VEVENT"


class Action:
    auto_rollback = lambda *args: nullcontext()

    def rollback(self, a, b):
        self.result = "ignored"

    async def run(self, *args):
        self.result = "sent"


async def check(src, dst, expected, reverse=False):
    async def get(href):
        return NS(raw=dst), "v1"

    meta = NS(href="/item", etag="v1") if dst else None
    a = NS(status=NS(get_new=lambda uid: meta), storage=NS(get=get))
    b = NS()
    op = Action()
    op.ident = "item"
    op.dest = b if reverse else a
    if src:
        op.item = NS(raw=src)
    await op.run(a, b, None, None)
    assert op.result == expected


async def test():
    guard.install(NS(Action=Action), owner)
    for src, dst in [(other, None), (other, mine), (mine, other),
                     (plain, other), (None, other)]:
        await check(src, dst, "ignored")
        await check(src, dst, "sent", True)
    for src, dst in [(mine, None), (plain, None), (mine, mine), (None, mine),
                     (None, plain), (plain, plain)]:
        await check(src, dst, "sent")


asyncio.run(test())
