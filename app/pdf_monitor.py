"""Cached real extraction probe. Public readiness never launches a worker."""
import asyncio
import json
import os
import time
from app import pdf_extract

_status = 'unavailable'
_checked = 0.0


def synthetic_document():
    stream = b'BT /F1 12 Tf 40 700 Td (Gateway PDF probe) Tj ET'
    objects = [b'<< /Type /Catalog /Pages 2 0 R >>',
        b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
        b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>',
        b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
        b'<< /Length '+str(len(stream)).encode()+b' >>\nstream\n'+stream+b'\nendstream']
    data = bytearray(b'%PDF-1.4\n')
    offsets = [0]
    for i, obj in enumerate(objects, 1):
        offsets.append(len(data))
        data.extend(str(i).encode()+b' 0 obj\n'+obj+b'\nendobj\n')
    xref = len(data)
    data.extend(b'xref\n0 6\n0000000000 65535 f \n')
    for offset in offsets[1:]:
        data.extend(f'{offset:010d} 00000 n \n'.encode())
    data.extend(f'trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n'.encode())
    return bytes(data)


def probe():
    global _status, _checked
    if not pdf_extract._slot.acquire(blocking=False):
        return  # Never queue ahead of a user; previous success expires if stale.
    try:
        pdf_extract.validate_environment()
        result = json.loads(pdf_extract.run_sandbox(pdf_extract.sandbox_endpoint(), synthetic_document()))
        _status = 'ready' if result == {'text': 'Gateway PDF probe', 'pages': 1} else 'unavailable'
    except Exception:
        _status = 'unavailable'
    finally:
        _checked = time.monotonic()
        pdf_extract._slot.release()


def readiness():
    if os.environ.get('PDF_UPLOAD_ENABLED', 'false') == 'false':
        return 'disabled'
    if os.environ.get('PDF_UPLOAD_ENABLED') != 'true':
        return 'unavailable'
    return _status if 0 <= time.monotonic() - _checked < 150 else 'unavailable'


async def monitor():
    while True:
        if os.environ.get('PDF_UPLOAD_ENABLED') == 'true':
            await asyncio.to_thread(probe)
        await asyncio.sleep(60)
