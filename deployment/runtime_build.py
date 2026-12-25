"""Private deployment evidence. Never changes registry or scheduling behavior."""
import hashlib
import json
import os
from pathlib import Path
import platform
import types

ROOT = Path(__file__).resolve().parents[1]


def _constants(code):
    for value in code.co_consts:
        if isinstance(value, types.CodeType):
            yield from _constants(value)
        elif isinstance(value, str):
            yield value


def _code_digest(code):
    """Fingerprint loaded bytecode, not inspect.getsource's on-disk text."""
    def encode(value):
        if isinstance(value, types.CodeType):
            return {'code': value.co_code.hex(), 'constants': [encode(x) for x in value.co_consts],
                    'names': value.co_names, 'variables': value.co_varnames,
                    'free': value.co_freevars, 'cells': value.co_cellvars,
                    'flags': value.co_flags, 'exception_table': value.co_exceptiontable.hex()}
        if isinstance(value, (tuple, frozenset)):
            items = [encode(x) for x in value]
            if isinstance(value, frozenset):
                items.sort(key=lambda x: json.dumps(x, sort_keys=True))
            return {'type':type(value).__name__, 'items':items}
        return {'type': type(value).__name__, 'value': repr(value)}
    return hashlib.sha256(json.dumps(encode(code), sort_keys=True).encode()).hexdigest()


def build_identity(master=None):
    paths = [ROOT/'registry_snapshot_server.py', *sorted((ROOT/'deployment').glob('*.py')),
             ROOT/'deployment/queue_schema.sql']
    files = {p.relative_to(ROOT).as_posix(): hashlib.sha256(
        p.read_bytes().replace(b'\r\n', b'\n')).hexdigest() for p in paths}
    identity = {'commit': os.environ.get('RENDER_GIT_COMMIT', ''),
                'instance': os.environ.get('RENDER_INSTANCE_ID', 'local'),
                'python': platform.python_version(), 'files': files}
    if master is not None:
        code = master.search_mi_name_fallback.__code__
        identity['loaded_mi_sha256'] = _code_digest(code)
        identity['loaded_mi_budget_policy'] = 'MI_EIN_EMPTY_NAME_BUDGET_EXHAUSTED' in set(_constants(code))
    return identity
