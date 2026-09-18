#!/usr/bin/env python3
"""Fail-closed URL parity against an independent full FE catalog.

Run with the SDK installed in the interpreter being certified. This checks actual
runtime discovery, not just a candidate spec. Request-contract tests remain separate.
"""
import argparse
import json
from pathlib import Path
from optiply.spec import load_spec, default_spec_path
from optiply.production_surface import compare, route_key, EXCLUDED_RESOURCES

import hashlib
from optiply import params as policy


def contract_fingerprints(spec):
    """Static request/response contract identity, not live proof or approval."""
    def clean(value):
        if isinstance(value,dict):
            return {k:clean(v) for k,v in value.items() if k not in ('description','summary','tags') and not k.startswith('x-fe-source')}
        if isinstance(value,list): return [clean(v) for v in value]
        return value
    def refs(value):
        if isinstance(value,dict):
            for k,v in value.items():
                if k=='$ref' and isinstance(v,str) and v.startswith('#/definitions/'): yield v.split('/')[-1]
                else: yield from refs(v)
        elif isinstance(value,list):
            for v in value: yield from refs(v)
    fingerprints={}
    for op in spec:
        raw=spec.raw_operation(op)
        definitions={}; pending=list(refs(raw))
        while pending:
            name=pending.pop()
            if name in definitions: continue
            definitions[name]=spec.document['definitions'][name]
            pending.extend(refs(definitions[name]))
        payload={'origin':op.origin,'path':op.path,'method':op.method,'contract':raw,
                 'consumes':op.consumes,'produces':op.produces,'definitions':definitions}
        fingerprints[op.operation_id]=hashlib.sha256(json.dumps(clean(payload),sort_keys=True,separators=(',',':')).encode()).hexdigest()
    return fingerprints


def audit(expected, spec, expected_contracts=None):
    all_rows=expected['routes']
    rows=[r for r in all_rows if r['resource'] not in EXCLUDED_RESOURCES]
    resources=[r['resource'] for r in rows]
    if len(set(resources))!=len(resources):
        raise ValueError('Duplicate resource keys in independent catalog')
    report=compare(all_rows,spec.document)
    discovered=list(spec)
    raw_count=report['operation_count']
    if len(discovered)!=raw_count:
        raise ValueError('Runtime discovery drops or shadows spec operations')
    index={}; invalid_bindings=[]
    configured={r['resource']:route_key(r['url']) for r in rows}
    for op in discovered:
        for resource in op.resources:
            if configured.get(resource)!=route_key(op.origin+op.path):
                invalid_bindings.append({'resource':resource,'operation_id':op.operation_id})
            else: index.setdefault(resource,[]).append(op.operation_id)
    report['source']=expected['source']
    report['resource_bindings']=[{'resource':r['resource'],'url':r['url'],
        'operation_ids':sorted(index.get(r['resource'],[]))} for r in rows]
    report['runtime_operation_count']=len(discovered)
    report['transport_blockers']=[{'operation_id':op.operation_id,'reason':op.transport_blocker}
                                  for op in discovered if op.transport_blocker]
    report['known_runtime_blockers']=[op.operation_id for op in discovered if op.operation_id in policy.PAPIV2_REQUIRED or policy.verification(op.operation_id)=='live-broken']
    report['mcp_only_blockers']=[op.operation_id for op in discovered if op.mcp_blocker]
    report['unbound_configured_resources']=[r['resource'] for r in rows if r['resource'] not in index]
    report['invalid_resource_bindings']=invalid_bindings
    actual=contract_fingerprints(spec)
    reviewed=(expected_contracts or {}).get('operations',{})
    supplied=bool(expected_contracts and expected_contracts.get('source') and reviewed)
    report['contract_verification']='compared-to-independent-review-baseline' if supplied else 'missing-independent-reviewed-contracts'
    report['contract_mismatches']=sorted(k for k in set(actual)|set(reviewed) if actual.get(k)!=reviewed.get(k)) if supplied else []
    report['request_contracts_match']=supplied and not report['contract_mismatches']
    report['candidate_surface_ready']=bool(report['matches_configured_urls'] and report['request_contracts_match'] and not any(report[k] for k in ('transport_blockers','known_runtime_blockers','unbound_configured_resources','invalid_resource_bindings')))
    report['mcp_surface_ready']=report['candidate_surface_ready'] and not report['mcp_only_blockers']
    report['publication_authorized']=False
    report['verification_scope']='static URL/resource/contract reconciliation; offline transport tests, live compatibility and delivery remain separate'
    return report

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--expected-catalog',type=Path,required=True)
    p.add_argument('--report',type=Path)
    p.add_argument('--expected-contracts',type=Path,help='Independent source-reviewed contract fingerprint baseline; omission keeps readiness false')
    args=p.parse_args()
    import optiply.spec as module
    bundled=Path(module.__file__).parent
    if args.expected_catalog.resolve().is_relative_to(bundled.resolve()):
        p.error('Expected catalog must be independent, not the co-shipped allowlist')
    if args.expected_contracts and args.expected_contracts.resolve().is_relative_to(bundled.resolve()):
        p.error('Contract baseline must be independent of the installed package')
    contracts=json.loads(args.expected_contracts.read_text()) if args.expected_contracts else None
    result=audit(json.loads(args.expected_catalog.read_text()),load_spec(default_spec_path()),contracts)
    text=json.dumps(result,sort_keys=True,indent=2)+'\n'
    if args.report: args.report.write_text(text)
    print(json.dumps({k:v for k,v in result.items() if k not in ('resource_bindings','missing_configured_urls')},indent=2))
    return 0 if result['candidate_surface_ready'] else 1
if __name__=='__main__': raise SystemExit(main())
