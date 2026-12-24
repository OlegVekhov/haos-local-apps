import asyncio
from types import SimpleNamespace as NS
import guard

uid = 'sample'
owner = 'me@example.org'
data = """BEGIN:VCALENDAR
METHOD:REQUEST
BEGIN:VEVENT
UID:sample
DTSTART:20261224T090000Z
DTEND:20261224T110000Z
DTSTAMP:20261223T090000Z
SUMMARY:Test
DESCRIPTION:Details
LOCATION:Office
ORGANIZER:mailto:other@example.org
ATTENDEE:mailto:me@example.org
BEGIN:VALARM
ACTION:EMAIL
END:VALARM
END:VEVENT
END:VCALENDAR"""
copy = guard.personal_copy(data, uid, owner)
assert copy and 'SUMMARY:Test' in copy and guard.MARK in copy
assert not any(k in copy for k in ('METHOD:', 'ATTENDEE', 'ORGANIZER', 'VALARM', 'mailto:'))
for bad in (data.replace('sample','other'), data.replace('other@','me@'),
            data.replace('SUMMARY:', 'RRULE:FREQ=DAILY\nSUMMARY:')):
    assert guard.personal_copy(bad, uid, owner) is None

class Upload:
    ident = uid
    item = NS(raw=data.replace('Test', 'Rescheduled'))

class Update:
    ident = uid
    item = Upload.item

async def check():
    async def get(href):
        return NS(raw=old), 'v1'

    sync = NS(Upload=Upload, Update=Update)
    meta = None
    a = NS(status=NS(get_new=lambda u: meta), storage=NS(get=get))
    op = Upload()
    op.dest = a
    assert await guard.mirror_item(op, sync, a, owner)
    meta = NS(href='/event', etag='v1')
    assert not await guard.mirror_item(op, sync, a, owner)
    op = Update()
    op.dest = a
    old = copy
    assert 'Rescheduled' in await guard.mirror_item(op, sync, a, owner)
    old = data
    assert not await guard.mirror_item(op, sync, a, owner)
    old = copy
    meta.etag = 'v2'
    assert not await guard.mirror_item(op, sync, a, owner)
    op.dest = NS()
    assert not await guard.mirror_item(op, sync, a, owner)

asyncio.run(check())


from datetime import datetime, timezone
now = datetime(2026, 12, 24, 8, tzinfo=timezone.utc)
local = data.replace("BEGIN:VEVENT", "BEGIN:VTIMEZONE\nBEGIN:STANDARD\nEND:STANDARD\nEND:VTIMEZONE\nBEGIN:VEVENT").replace("DTSTART:20261224T090000Z", "DTSTART;TZID=Europe/Moscow:20261224T120000")
assert guard.personal_copy(local, uid, owner) == copy
assert guard.upcoming(copy, now)
assert not guard.upcoming(copy, now.replace(hour=10))
assert not guard.upcoming(copy.replace("SUMMARY:Test", "STATUS:CANCELLED"), now)
assert not guard.upcoming(None, now)

import sys
from contextlib import nullcontext
import sqlite3
class Action:
    auto_rollback = lambda *args: nullcontext()
    def rollback(self, *args):
        self.result = "ignored"
    async def run(self, *args):
        self.result = "sent"

class Put(Action):
    ident = uid

async def flow():
    db = sqlite3.connect(":memory:")
    a = NS(status=NS(get_new=lambda u: None))
    b = NS()
    guard.install(NS(Action=Action, Upload=Put, Update=Update), owner, registry=db)
    op = Put()
    op.dest = a
    op.item = NS(raw=data.replace("2026", "2000"))
    await op.run(a,b,None,None)
    assert op.result == "ignored"
    op.item = NS(raw=data.replace("2026", "2099"))
    sys.modules["vdirsyncer.vobject"] = NS(Item=lambda raw: NS(raw=raw))
    await op.run(a,b,None,None)
    assert op.result == "sent" and guard.MARK in op.item.raw
    assert db.execute("SELECT uid FROM copies").fetchall() == [(uid,)]
    op.dest = b
    await op.run(a,b,None,None)
    assert op.result == "ignored"

asyncio.run(flow())
