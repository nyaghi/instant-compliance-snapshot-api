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
    manifest_path=ROOT/'downloadable-state-data.json'
    if manifest_path.exists():
        manifest=json.loads(manifest_path.read_text(encoding='utf8'))
        sources={}
        for state,entry in manifest.get('states',{}).items():
            assets={}
            for asset in entry.get('assets',[]):
                path=(ROOT/asset['path']).resolve()
                if not path.is_relative_to(ROOT.resolve()):raise ValueError('Data asset outside build')
                actual=hashlib.sha256(path.read_bytes()).hexdigest()
                assets[asset['path']]={'sha256':actual,'matches_manifest':actual==asset['sha256']}
            sources[state]={'downloaded_at':entry.get('downloaded_at'),'source_date':entry.get('source_date'),
                            'record_count':entry.get('record_count'),'assets':assets}
        identity['downloadable_sources']=sources
    if master is not None:
        code = master.search_mi_name_fallback.__code__
        identity['loaded_mi_sha256'] = _code_digest(code)
        identity['loaded_mi_budget_policy'] = 'MI_EIN_EMPTY_NAME_BUDGET_EXHAUSTED' in set(_constants(code))
    return identity
