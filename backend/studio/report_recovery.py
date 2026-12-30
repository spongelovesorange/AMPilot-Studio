"""Recover the report actually interrupted by Retry, without replaying science tools."""
import json

from runtime.studio_store import RESUMABLE


def report_recovery(store, thread_id, task_id, snapshot):
    tasks={t['id']:t for t in snapshot.get('tasks',[])}
    ancestors = store.retry_ancestors(thread_id, task_id)
    explicit_retry = bool(ancestors)
    if not explicit_retry:
        previous = next((t for t in reversed(snapshot.get('tasks', [])) if t['id'] != task_id), None)
        if not previous or previous['status'] not in RESUMABLE:
            return None
        ancestors = [previous['id'], *store.retry_ancestors(thread_id, previous['id'])]
    with store.connect() as db:
        for origin in ancestors:
            task=tasks.get(origin)
            if not task or task['status'] not in RESUMABLE:return None
            if any(d.get('task_id')==origin and d.get('status') in {'saved','review_required'} for d in snapshot.get('deliveries',[])):return None
            event=db.execute("SELECT data FROM events WHERE thread_id=? AND task_id=? AND kind IN ('tool.started','report.draft') AND json_extract(data,'$.name')='assemble_research_report' ORDER BY seq DESC LIMIT 1",(thread_id,origin)).fetchone()
            if event:
                from studio.tools import TOOL_SPECS, StudioTools
                args=StudioTools.normalize_arguments('assemble_research_report',json.loads(event['data'])['arguments'])
                allowed=next(s for s in TOOL_SPECS if s['name']=='assemble_research_report')['parameters']['properties']
                review=db.execute("SELECT data FROM events WHERE thread_id=? AND task_id=? AND kind='quality.review' ORDER BY seq DESC LIMIT 1",(thread_id,origin)).fetchone()
                linked={v for k,v in args.items() if k in {'evaluation_id','formulation_id'} and isinstance(v,str)}|set(args.get('evaluation_ids') or [])
                return {'task_id':origin,'explicit_retry':explicit_retry,'arguments':{k:v for k,v in args.items() if k in allowed},
                        'removed_invalid_fields':[k for k in args if k not in allowed],
                        'last_review':json.loads(review['data']) if review else None,
                        'saved_results':[i for i in snapshot.get('research_items',[]) if i['id'] in linked or (i.get('task_id')==origin and i['kind']=='generation')]}
    return None


def protected_recovery_tools(recovery):
    """Only a report Retry is constrained; a fresh user direction retains freedom."""
    if not recovery or not recovery['explicit_retry']:return set()
    kinds={i['kind'] for i in recovery['saved_results']}
    return {name for name,kind in [('prepare_candidates','generation'),('evaluate_candidates','evaluation'),('review_formulation','formulation')] if kind in kinds}
