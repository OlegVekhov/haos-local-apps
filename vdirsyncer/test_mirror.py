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
