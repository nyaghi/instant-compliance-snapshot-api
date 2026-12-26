"""Observed NJ public portal schemas; preserve original responses unchanged.

The December 2026 public entity replaces account.name/accountnumber with
crsm_charitypublic.crsm_name/crsm_registrationnumber. These are source field
aliases, not organization aliases or identity/status exceptions.
"""
from html.parser import HTMLParser
import re

SCHEMAS = {
    'Portal - Charity - Public Search Subgrid': {
        'entity': 'account', 'name': 'name', 'credential': 'accountnumber',
    },
    'Portal - Charity Public - Public Search Subgrid': {
        'entity': 'crsm_charitypublic', 'name': 'crsm_name', 'credential': 'crsm_registrationnumber',
    },
}
PUBLIC_ALIASES = {'crsm_name': 'name', 'crsm_registrationnumber': 'accountnumber'}


def view_from_page(source):
    """Use only the list explicitly configured on the original public page."""
    class Page(HTMLParser):
        def __init__(self): super().__init__(convert_charrefs=True); self.views=[]
        def handle_starttag(self, tag, attrs):
            if tag == 'pages-grid':
                values=[value for key,value in attrs if key=='list-id']
                self.views.extend(values if len(values)==1 else [None])
    if not isinstance(source,str): return None
    p=Page(); p.feed(source)
    return p.views[0] if len(p.views)==1 and p.views[0] in SCHEMAS else None


def configuration_schema(data, view):
    """Reject unknown/mixed layouts instead of accepting whichever fields fit."""
    schema=SCHEMAS.get(view)
    if not schema or not isinstance(data,dict) or data.get('filterenabled') is not False: return None
    layouts=data.get('layouts')
    if not isinstance(layouts,list) or len(layouts)!=1 or not isinstance(layouts[0],dict): return None
    layout=layouts[0]; config=layout.get('Configuration')
    if not isinstance(config,dict) or not isinstance(layout.get('Columns'),list): return None
    columns=[c.get('LogicalName') for c in layout['Columns'] if isinstance(c,dict)]
    required={schema['name'],schema['credential'],'crsm_federalein','crsm_filestanding'}
    if (layout.get('ViewName')!=view or config.get('ViewId')!=data.get('defaultViewId')
            or config.get('EntityName')!=schema['entity'] or config.get('Search',{}).get('Enabled') is not True
            or not required.issubset(columns) or len(columns)!=len(set(columns))): return None
    return schema


def grid_attributes(record):
    """Canonical parser view of one record; never mutate archived source JSON."""
    if not isinstance(record,dict): return None
    attrs=record.get('Attributes')
    if not isinstance(attrs,list) or any(not isinstance(a,dict) or not isinstance(a.get('Name'),str) for a in attrs): return None
    names=[a['Name'] for a in attrs]
    if len(names)!=len(set(names)): return None
    public=bool(set(names)&set(PUBLIC_ALIASES))
    legacy=bool(set(names)&{'name','accountnumber'})
    if public and legacy: return None
    if public:
        if record.get('EntityName')!='crsm_charitypublic' or 'crsm_name' not in names: return None
        return [{**a,'Name':PUBLIC_ALIASES.get(a['Name'],a['Name'])} for a in attrs]
    if record.get('EntityName') not in (None,'account') or 'name' not in names: return None
    return attrs


def detail_aliases(source):
    """Recognize the complete new read-only form without rewriting its HTML."""
    class Form(HTMLParser):
        def __init__(self): super().__init__(convert_charrefs=True); self.ids=set(); self.entities=[]
        def handle_starttag(self,tag,attrs):
            a=dict(attrs)
            if tag in {'input','textarea','select'}: self.ids.add(a.get('id'))
            if tag=='input' and str(a.get('id','')).endswith('_EntityName'): self.entities.append(a.get('value'))
    if not isinstance(source,str): return {}
    p=Form(); p.feed(source)
    if not p.ids.intersection(PUBLIC_ALIASES): return {}
    if (p.ids.intersection({'name','accountnumber'}) or not set(PUBLIC_ALIASES).issubset(p.ids)
            or not p.entities or set(p.entities)!={'crsm_charitypublic'}): return None
    return PUBLIC_ALIASES


def detail_record_id(source):
    """Bind a public detail's original entity metadata to its navigation ID."""
    class Record(HTMLParser):
        def __init__(self): super().__init__(convert_charrefs=True); self.ids=[]
        def handle_starttag(self,tag,attrs):
            a=dict(attrs)
            if tag=='input' and str(a.get('id','')).endswith('_EntityID'):
                self.ids.append(a.get('value'))
    if not detail_aliases(source): return None
    p=Record(); p.feed(source)
    if not p.ids or len(set(p.ids))!=1: return None
    value=p.ids[0]
    return value if isinstance(value,str) and re.fullmatch(r'[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}',value) else None
