"""Read the actual BOSS license pixels before accepting a native DC archive.

DOM metadata can advance before Chrome paints a reused source tab. Never use
that metadata as a substitute for the credential printed in the photograph.
"""
from collections import OrderedDict
from datetime import datetime
import hashlib, io, json, math, re, threading, time

DETAILS=frozenset({'https://boss.dc.gov/licensing/license-details',
                   'https://boss.dc.gov/homepage/license-details'})
LABELS=('Licensee','Trade Name','License Category','License Activity','License Number',
        'Premise Address','License Status','Issue Date','Expiration Date')
_LOCK=threading.Lock()
_ENGINE=None
_ROWS=OrderedDict()

class PixelBindingError(ValueError):
    pass

def key(value):
    return re.sub(r'[^a-z0-9]','',str(value).casefold())

def expected_fields(asset):
    text=asset.get('public_text','')
    if asset.get('dc_primary_license_text') is not None:
        primary=asset['dc_primary_license_text']
        if not isinstance(primary,str) or not isinstance(text,str) or not text.startswith(primary+'\n'):
            raise PixelBindingError('DC primary license text is not bound to the combined source')
        text=primary
    if not isinstance(text,str) or text.count('License Information')!=1:
        raise PixelBindingError('DC image lacks bound license fields')
    end='Licensee Information' if 'Licensee Information' in text else 'Registered/Resident Agent Information'
    section=text.split('License Information',1)[1].split(end,1)[0]
    lines=[v.strip() for v in section.splitlines() if v.strip()]
    if any(lines.count(label)!=1 for label in LABELS):
        raise PixelBindingError('DC image field labels are ambiguous')
    places=[lines.index(label) for label in LABELS]
    if places!=sorted(places):raise PixelBindingError('DC image field order changed')
    values={label:' '.join(lines[places[i]+1:places[i+1] if i+1<len(places) else len(lines)])
            for i,label in enumerate(LABELS)}
    if values['License Number']!=asset.get('identifier'):
        raise PixelBindingError('DC image credential differs from archive')
    return {label:values[label] for label in ('License Number','License Status','Issue Date','Expiration Date')}

def native_rows(raw,deadline,panel=None):
    """Cache only independently read pixel tokens, never expected field values."""
    global _ENGINE
    digest=hashlib.sha256(raw).hexdigest()+':'+json.dumps(panel,separators=(',',':'))
    if not _LOCK.acquire(timeout=max(0,min(8,deadline-time.monotonic()))):
        raise PixelBindingError('DC native image reader unavailable')
    try:
        if digest in _ROWS:
            _ROWS.move_to_end(digest);return _ROWS[digest]
        from PIL import Image
        from rapidocr_onnxruntime import RapidOCR
        if _ENGINE is None:
            _ENGINE=RapidOCR(intra_op_num_threads=1,inter_op_num_threads=1,
                             det_limit_type='max',det_limit_side_len=1600)
        if time.monotonic()>=deadline:raise PixelBindingError('DC native image read deadline')
        with Image.open(io.BytesIO(raw)) as original:
            picture=original.convert('RGB')
            if panel is not None:
                if (not isinstance(panel,list) or len(panel)!=6
                        or any(type(v) not in (int,float) or not math.isfinite(v) for v in panel)):
                    picture.close();raise PixelBindingError('DC native panel geometry is invalid')
                x,y,w,h,vw,vh=panel
                if not (0<=x<vw<=5000 and 0<=y<vh<=5000 and w>0 and h>0
                        and x+w<=vw+1 and y+h<=vh+1):
                    picture.close();raise PixelBindingError('DC native panel geometry is invalid')
                sx,sy=original.width/vw,original.height/vh
                crop=picture.crop((max(0,int(x*sx)),max(0,int(y*sy)),
                                   min(original.width,math.ceil((x+w)*sx)),min(original.height,math.ceil((y+h)*sy))))
                picture.close();picture=crop
            height=picture.height
            try:read,_=_ENGINE(picture,use_cls=False)
            finally:picture.close()
        if time.monotonic()>=deadline:raise PixelBindingError('DC native image read deadline')
        rows=[]
        for box,text,confidence in read or []:
            if float(confidence)<.86:continue
            rows.append({'text':str(text).strip(),'confidence':float(confidence),
                         'left':min(float(x) for x,_ in box),'right':max(float(x) for x,_ in box),
                         'top':min(float(y) for _,y in box),'bottom':max(float(y) for _,y in box)})
        if not rows:raise PixelBindingError('DC native image has no readable fields')
        result={'rows':rows,'height':height}
        _ROWS[digest]=result
        while len(_ROWS)>128:_ROWS.popitem(last=False)
        return result
    finally:_LOCK.release()

def printed_fields(rows,panel_bottom=None):
    headers=[r for r in rows if key(r['text'])=='licenseinformation']
    ends=[r for r in rows if key(r['text']) in {'licenseeinformation','registeredresidentagentinformation'}]
    if len(headers)!=1 or not ends and panel_bottom is None:raise PixelBindingError('DC photographed license panel is incomplete')
    start=headers[0]['bottom'];end=min([r['top'] for r in ends if r['top']>start]+([panel_bottom] if panel_bottom is not None else []))
    panel=[r for r in rows if r['top']>=start and r['bottom']<=end]
    anchors=[r for r in panel if key(r['text']) in {key(v) for v in LABELS}]
    values={}
    for label in ('License Number','License Status','Issue Date','Expiration Date'):
        found=[r for r in anchors if key(r['text'])==key(label)]
        if len(found)!=1:raise PixelBindingError('DC photographed credential field is unreadable')
        anchor=found[0];height=max(1,anchor['bottom']-anchor['top'])
        next_labels=[r['top'] for r in anchors if r['top']>anchor['bottom']
                     and abs(r['left']-anchor['left'])<height*2]
        stop=min([end,*next_labels]);columns=[r['left'] for r in anchors if r['left']>anchor['left']+height*4]
        right=min(columns) if columns else float('inf')
        tokens=[r for r in panel if r['top']>=anchor['bottom']-2 and r['bottom']<=stop+2
                and r['left']>=anchor['left']-height and r['right']<right-2]
        tokens.sort(key=lambda r:(round(r['top']/max(1,height/2)),r['left']))
        if not tokens:raise PixelBindingError('DC photographed credential value is missing')
        values[label]=' '.join(r['text'] for r in tokens)
    return values

def normalized(label,value):
    if label in {'Issue Date','Expiration Date'}:
        try:return datetime.strptime(value.replace(' ',''),'%m/%d/%Y').date().isoformat()
        except ValueError:return key(value)
    return key(value)

def validate(asset,pages,deadline):
    expected=expected_fields(asset)
    if not pages:raise PixelBindingError('DC photograph is missing')
    read=native_rows(pages[0],deadline,asset.get('dc_source_panel'))
    actual=printed_fields(read['rows'],read['height'] if asset.get('dc_source_panel') is not None else None)
    if any(normalized(k,actual[k])!=normalized(k,v) for k,v in expected.items()):
        raise PixelBindingError('DC photograph shows a different license or filing period')
    return {'schema':1,'source_image_sha256':hashlib.sha256(pages[0]).hexdigest(),
            **({'native_panel':asset['dc_source_panel']} if asset.get('dc_source_panel') is not None else {}),
            'printed_fields':actual}
