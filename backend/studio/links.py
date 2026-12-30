"""Links that can actually be used as public citation destinations."""
import re
from urllib.parse import urlsplit


def pin_document_sequence_links(content, thread_id, versions):
    """Project legacy links into a versioned reading copy; never edit the source."""
    figures = set(re.findall(r'!\[[^\]]*\]\(figure:(research_[a-f0-9]{20})\)', content))
    pattern = r'(?<!!)\[([^\]]*)\]\((/#sequence/' + re.escape(thread_id) + r'/(research_[a-f0-9]{20}))\)'
    def link(match):
        saved = versions.get(match[3], {})
        if saved.get("figure_id") in figures and isinstance(saved.get("version"), int) and saved["version"] > 0:
            return f'[{match[1]}]({match[2]}?version={saved["version"]})'
        suffix = ' · current review; original version unspecified'
        label = match[1] if match[1].endswith(suffix) else match[1] + suffix
        return f'[{label}]({match[2]})'
    return re.sub(pattern, link, content)


def sequence_workspace_links(content, thread_id, workspace_url=None):
    """Keep sequence links on the exporting instance, including offline copies."""
    if not workspace_url:
        return content
    base = public_source_url(workspace_url)
    if not base or urlsplit(base).query or urlsplit(base).fragment:
        raise ValueError('A valid AMPilot workspace address is required for export links.')
    pattern = r'\]\((/#sequence/' + re.escape(thread_id) + r'/(?:research|file)_[a-f0-9]{20}(?:\?version=[1-9][0-9]*)?)\)'
    return re.sub(pattern, lambda match: '](' + base.rstrip('/') + match[1] + ')', content)


def public_source_url(value):
    if not isinstance(value, str) or not value:
        return ''
    # Library references such as 'https://... (POST ID: 123)' are lookup
    # instructions, not direct URLs. Preserve them in the source record.
    if any(c.isspace() or ord(c) < 32 or ord(c) == 127 or c in '<>"\\' for c in value):
        return ''
    try:
        parsed = urlsplit(value)
        if parsed.scheme not in {'http', 'https'} or not parsed.hostname or parsed.username or parsed.password:
            return ''
        parsed.port  # Reject malformed ports without making a request.
    except ValueError:
        return ''
    return value


def normalize_local_document_links(store, thread_id, content):
    """Repair only known, owned typed links; never guess a destination from prose."""
    snapshot=store.snapshot(thread_id)
    files={f["id"]:f for f in snapshot["attachments"]}
    def file_link(match):
        ident=match[1]
        if ident not in files or files[ident]["payload"].get("format")!="genbank":
            raise ValueError("A file ID is not an editable document. Use an existing document artifact_id or open_sequence_map for an owned GenBank file.")
        return f"](/#sequence/{thread_id}/{ident})"
    content=re.sub(r"\]\(document:(file_[a-f0-9]{20})\)",file_link,content)
    def reversed_route(match):
        if match[1]!=thread_id or match[2] not in files:
            raise ValueError("The map link must reference a file owned by this research. Use open_sequence_map to get its actual URL.")
        return f"](/#sequence/{thread_id}/{match[2]})"
    return re.sub(r"\]\(#/sequence/(thread_[a-f0-9]{20})/(file_[a-f0-9]{20})\)",reversed_route,content)
