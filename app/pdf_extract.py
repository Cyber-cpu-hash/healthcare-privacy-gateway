"""Memory-only PDF transport to an OS-isolated, resource-limited parser."""
import json
import os
from pathlib import Path
import sys
import socket
import stat
import threading
import time

from app.bedrock import GenerationError
from app.text_security import validate_note_characters
from app.chat_masking import RESERVED_TOKEN
from app.pdf_worker import MAX_BYTES, MAX_TEXT, MAX_PAGES, DOCX_MIME
from app.input_guard import suspicious_instructions

_slot = threading.BoundedSemaphore(1)
WALL_SECONDS = 8
MAX_OUTPUT = 220000  # JSON escaping of 18,000 supplementary Unicode characters.


def validate_environment():
    enabled = os.environ.get('PDF_UPLOAD_ENABLED', 'false')
    if enabled == 'false':
        return
    if enabled != 'true':
        raise RuntimeError('PDF_UPLOAD_ENABLED must be true or false')
    try:
        sandbox_endpoint()
        import resource
        if resource.getrlimit(resource.RLIMIT_CORE)[0] != 0:
            raise ValueError('Core dumps enabled')
        if Path('/proc/swaps').read_text().strip().splitlines()[1:]:
            raise ValueError('Swap enabled')
    except Exception:
        raise RuntimeError('PDF uploads require the Linux PDF socket sandbox, disabled core dumps and disabled swap') from None


def sandbox_endpoint():
    endpoint = Path('/run/gateway-pdf.sock')
    if (os.environ.get('PDF_UPLOAD_ENABLED') != 'true' or sys.platform != 'linux'
            or not endpoint.exists()):
        raise GenerationError('PDF_UNAVAILABLE', 503)
    info = endpoint.stat()
    if not stat.S_ISSOCK(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o007:
        raise GenerationError('PDF_UNAVAILABLE', 503)
    return str(endpoint)


def run_sandbox(endpoint, data):
    # A root-managed systemd socket launches one fresh, confined worker. No
    # caller-controlled command, path or environment enters that service.
    output = bytearray()
    deadline = time.monotonic() + WALL_SECONDS
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
            connection.settimeout(WALL_SECONDS)
            connection.connect(endpoint)
            connection.sendall(data)
            connection.shutdown(socket.SHUT_WR)
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise GenerationError('PDF_TIMEOUT', 422)
                connection.settimeout(remaining)
                chunk = connection.recv(min(65536, MAX_OUTPUT + 1 - len(output)))
                if not chunk:
                    break
                output.extend(chunk)
                if len(output) > MAX_OUTPUT:
                    raise GenerationError('PDF_REJECTED', 422)
        return bytes(output)
    except TimeoutError:
        raise GenerationError('PDF_TIMEOUT', 422) from None
    finally:
        # systemd also enforces the worker lifetime independently of this caller.
        output.clear()


def extract_pdf(data, reserve, media_type='application/pdf'):
    endpoint = sandbox_endpoint()  # No unsandboxed fallback on Windows or Linux.
    word = media_type == DOCX_MIME
    rejected = 'DOCX_REJECTED' if word else 'PDF_REJECTED'
    if not 0 < len(data) <= MAX_BYTES or not data.startswith(b'PK\x03\x04' if word else b'%PDF-'):
        raise GenerationError(rejected, 422)
    if not _slot.acquire(blocking=False):
        raise GenerationError('PDF_BUSY', 503)
    try:
        allowance = reserve()
        if allowance != 'reserved':
            raise GenerationError('PDF_DAILY_LIMIT' if allowance == 'budget' else 'PDF_UNAVAILABLE',
                                  429 if allowance == 'budget' else 503)
        try:
            result = json.loads(run_sandbox(endpoint, data))
        except (OSError, ValueError):
            raise GenerationError('PDF_UNAVAILABLE', 503) from None
        if isinstance(result, dict) and set(result) == {'error'}:
            code = result['error']
            if word and code in ('DOCX_REVISIONS', 'DOCX_HIDDEN', 'DOCX_COMMENTS', 'DOCX_EXTERNAL'):
                raise GenerationError(code, 422)
            raise GenerationError(rejected, 422)
        if (not isinstance(result, dict) or set(result) != {'text', 'pages'}
                or type(result['text']) is not str or not 1 <= len(result['text']) <= MAX_TEXT
                or not result['text'].strip()
                or (word and result['pages'] is not None)
                or (not word and (type(result['pages']) is not int or not 1 <= result['pages'] <= MAX_PAGES))):
            raise ValueError('Invalid extraction')
        validate_note_characters(result['text'])
        if suspicious_instructions(result['text']):
            raise GenerationError('PDF_SUSPICIOUS_TEXT', 422)
        if RESERVED_TOKEN.search(result['text']):
            raise ValueError('Reserved placeholders')
        return result
    except GenerationError:
        raise
    except Exception:
        raise GenerationError(rejected, 422) from None
    finally:
        _slot.release()
