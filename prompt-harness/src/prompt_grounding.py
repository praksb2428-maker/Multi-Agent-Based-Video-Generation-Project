"""Deterministic source-clause coverage and citation checks; no semantic oracle."""
from src.harness_contracts import ContractError

CONTRACT_VERSION=3

class GroundingError(ContractError):
    def __init__(self,code):
        self.code=code
        super().__init__(code)

def assemble(requirements,order,texts=None):
    by_id={r['id']:r for r in requirements}
    if len(order)!=len(by_id) or set(order)!=set(by_id):
        raise GroundingError('requirement_coverage')
    return {polarity:'\n'.join(texts[key] if texts is not None else by_id[key]['text']
                             for key in order if by_id[key]['polarity']==polarity)
            for polarity in ('positive','negative')}

def review_items(context,stage):
    """Supply each approved clause beside its exact current counterpart."""
    translated={r['id']:r['english'] for r in context['english_pair']['translations']} if stage=='review3' else None
    return [{'id':r['id'],'polarity':r['polarity'],'source_quote':r['text'],
             'target_quote':translated[r['id']] if translated is not None else r['text']}
            for r in context['approved_intent']['requirements']]

def review_plan(ids,items):
    """A condition cites itself; aggregate checks cover the complete paired set."""
    clause_ids=[r['id'] for r in items]
    return [{'id':check_id,'citation_ids':[check_id] if check_id in clause_ids else list(clause_ids)}
            for check_id in ids]

def cited_evidence(value,context):
    """Quotes are resolved from the immutable request, never copied from model prose."""
    items={r['id']:r for r in context['review_items']}
    return {check['id']:[dict(items[key]) for key in check['citation_ids']] for check in value['checks']}

def validate_grounding(stage,value,context):
    if stage=='enhance':
        requirements=value['requirements']
        if value['enhanced_prompt']!='\n'.join(r['text'] for r in requirements):
            raise GroundingError('intent_clause_mismatch')
        pair=assemble(requirements,[r['id'] for r in requirements])
        if len(pair['positive'])>6000 or len(pair['negative'])>3000:
            raise GroundingError('intent_clause_limit')
        return
    requirements=context['approved_intent']['requirements']
    if stage in ('compose','refine'):
        expected=assemble(requirements,value['order'])
        if any(value[k]!=expected[k] for k in expected):
            raise GroundingError('unapproved_condition')
        return
    if stage=='translate':
        ids=[r['id'] for r in value['translations']]
        if len(ids)!=len(requirements) or set(ids)!={r['id'] for r in requirements}:
            raise GroundingError('translation_coverage')
        expected=assemble(requirements,context['source_pair']['order'],
                          {r['id']:r['english'] for r in value['translations']})
        if any(value[k]!=expected[k] for k in expected):
            raise GroundingError('translation_assembly')
        return
    if not stage.startswith('review'):return
    plans={r['id']:r['citation_ids'] for r in context['review_checks']}
    for check in value['checks']:
        finding=check['finding']
        # Each required clause has a nonempty mapped counterpart. Calling that
        # counterpart absent is unsupported; a meaning mismatch needs both quotes.
        if finding=='missing' or finding!={'pass':'equivalent','fail':'different','unverified':'uncertain'}[check['verdict']]:
            raise GroundingError('review_evidence_conflict')
        expected=plans.get(check['id'],[]);refs=check['citation_ids']
        if not expected or len(refs)!=len(expected) or set(refs)!=set(expected):
            raise GroundingError('review_evidence_conflict')
