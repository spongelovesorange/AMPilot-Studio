"""Narrow source-grounded checks for accidentally dropped count scales.

This does not infer scientific truth or convert measurements. It only catches
an exact pair of values and count units explicitly reported on a log scale in
a cited source, then written as linear counts in one prose fragment.
"""
import re
import unicodedata
from decimal import Decimal

_NUMBER = r'\d+(?:\.\d+)?'
_UNIT = r'CFU\s*(?:/\s*|\s+)(?:cm\s*(?:\^?2|²|\(-2\)|\^-2)|m[lL]|g)(?!\w)'
_PAIR = re.compile(rf'(?P<a>{_NUMBER})\s*(?:vs\.?|versus|与|和)\s*(?P<b>{_NUMBER})\s*(?P<unit>{_UNIT})', re.I)
_LOG = re.compile(r'log(?:arithmic)?\s*(?:\(?\s*10\s*\)?|₁₀)?\b|对数', re.I)


def _key(match):
    unit=unicodedata.normalize('NFKC',match['unit']).lower()
    unit=re.sub(r'[^a-z0-9]','',unit)
    return (Decimal(match['a']),Decimal(match['b']),unit)


def _has_scale(text,start):
    # Scope follows the same prose fragment. A preceding statement about a
    # different log reduction must not qualify a later linear-count claim.
    prefix=re.split(r'[;；,，。\n]',text[:start])[-1]
    return bool(_LOG.search(prefix))


def count_scale_findings(context):
    draft=context.get('draft',''); sources=context.get('cited_sources',[])
    by_id={s['id']:s for s in sources}
    findings=[]
    for paragraph in re.split(r'\n\s*\n',draft):
        if '|' in paragraph:continue  # A table may define its scale in a header.
        cited=set(re.findall(r'source:(s_[a-f0-9]{12})',paragraph))
        logarithmic={}; linear=set()
        for ident in cited:
            source=by_id.get(ident,{})
            excerpt=unicodedata.normalize('NFKC',source.get('excerpt') or '').replace('(.)','.')
            for found in _PAIR.finditer(excerpt):
                key=_key(found)
                if re.search(r'log\s*(?:\(\s*10\s*\)|10)\s*$',excerpt[:found.start()],re.I):logarithmic[key]=ident
                else:linear.add(key)
        for found in _PAIR.finditer(paragraph):
            key=_key(found)
            if key not in logarithmic or key in linear or _has_scale(paragraph,found.start()):continue
            quote=found.group()
            if draft.count(quote)!=1:continue  # Do not change another context sharing the same text.
            replacement=quote[:found.start('unit')-found.start()]+'log₁₀('+found['unit']+')'
            findings.append({'kind':'numeric_contradiction','quote':quote,'replacement':replacement,
                'correction':'Preserve the explicitly reported logarithmic scale for these same values and count units.',
                'basis':f"Cited source {logarithmic[key]} explicitly labels this exact value pair and unit as logarithmic; the draft omits that scale."})
    return findings[:3]
