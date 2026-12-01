"""Generative prompt contracts with selected intent and server-owned evidence."""
import re
from src.harness_contracts import ContractError,canonical
from src.prompt_agents import obj,string,array,validate,COMMON,STAGE_ROLES
from src.prompt_grounding import GroundingError

CONTRACT_VERSION=4
ROLES={
 'coordinator':'Code-owned approval, immutable bindings, six/seven calls and no retries; no model call.',
 'intent_enhancer':'''Develop useful image/video prompt candidates, not just a repetition. Preserve ALL explicit original meaning as R requirements (origin explicit). Propose concrete visual/action/composition/quality/exclusion improvements separately as P proposals (origin proposal); never present them as original facts. Each item has polarity, original_refs (server O IDs), reason, depends_on and conflicts_with. Requirements cannot depend on optional proposals. Proposals are unselected until the user chooses. TOPIC EXPANSION: For a short topic, act as a creative prompt engineer and propose ONE coherent, usable visual direction, not a handful of vague alternatives. Normally provide 5-7 substantial proposals: roughly 3-5 positive and 1-2 scene-specific negative groups. Cover subject/action readability, composition or camera, lighting/scene presentation, and for video timing/continuity when relevant. Each proposal can express a closely related group of details so the final writer can synthesize rather than concatenate tiny fragments. Include concrete exclusions useful for THIS scene (e.g. unintended limb deformation, frame flicker or identity drift for an animated dance) as negative proposals, preserving intentional stylization. Do not automatically add them to original requirements. Avoid a mere adjective list such as colorful background, dynamic scene, high quality. Proposed details must form a consistent direction; do not invent identity/gender/costume/specific setting or duration just to fill slots. Fewer proposals are appropriate for an already precise or deliberately minimal brief. If exclusions would conflict with intent, omit them and explain in unspecified. A proposed direction is still unapproved until selected. Preserve intentional distortion/glitch/style. Proposals must not contradict explicit requirements: constant motion cannot become variable speed, and a plain background cannot gain extra visual elements unless the original explicitly permits that. Do not propose replacing an explicit condition as a compatible improvement. Unspecified optional details are not blocking questions. Questions only for contradictions that prevent interpretation. Return the requirement list and separate proposals; the server builds the approval preview. Do not output an enhanced_prompt field. PURPOSE: For image, propose a single readable instant and one viewpoint; no changing angles, multi-action sequences or transitions unless the user explicitly requested a montage/multi-panel image. Freeze dance in a pose. For video, temporal development/continuity/camera changes may be proposals, but do not imply they are approved. Do not approve anything.''',
 'polarity_writer':'''Write professional, natural Positive/Negative prompts from selected approved meaning. SYNTHESIZE, do not just restate each selected clause. You MAY paraphrase, merge/split sentences and organize. When enough proposed detail has been approved, write a complete generation-ready visual description: establish the subject and action, then the approved composition, lighting, scene and style; for video integrate choreography/progression, camera behavior and continuity. Group related meaning into about 3-6 U units instead of one tiny unit per condition, while linking every covered requirement. With a rich approved brief, a useful English equivalent is often 80-160 words positive and 25-70 words negative, but these are guidance, never a quota or a reason to invent content. Sparse approved meaning should stay concise if the user declines expansion. Negative text should be compact excluded failure modes, e.g. unwanted shape distortion, identity drift, accidental flicker, rather than a sentence that only repeats 'no additional things'. Use only the exclusions actually approved. Avoid filler, vague quality slogans, repetitive subjects and instructions addressed to the user. Prefer direct visual descriptions over repeated 'should'/'must' clauses. Every U unit references selected requirements; cover every selected requirement. IDs/order cover all units once; positive/negative are exact newline joins of generated units by polarity. Do not add unselected proposals, default quality tags, identities, quantities, camera, background or timing. Negative units name excluded content preserving qualifiers, without double negation; empty if no exclusions approved. For refine repair omissions/additions/ambiguity within approved meaning, not just order. status rewritten means a complete pair; needs_new_intent means preserve previous pair and explain why new approval is needed. Never invent a new condition to obey a reviewer.''',
 'precision_reviewer':'''Compare ORIGINAL, SELECTED intent and ACTUAL source_pair in BOTH directions. F checks: all selected meaning appears somewhere in actual generated text. B checks: every meaning in each generated unit is authorized. Mapping refs are hints, NOT proof. AUTHORIZED BASELINE: approved_intent.requirements contains BOTH original R conditions AND user-selected P proposals. A selected P is authorized, not an addition error. G:original_preservation asks whether original meaning remains intact, NOT whether output equals original alone; compatible selected proposals must not fail it. Example: original dancing + selected dynamic lighting -> dancing with dynamic lighting is equivalent/pass/none. Unselected lighting or loss/contradiction of original meaning is still an error. Check original preservation, quantity, actor, polarity, qualifiers, spatial/temporal relations, style, purpose and contradictions. Equivalent paraphrase/word order is valid; missing literal words do not prove omission. Existing text can still omit PART of meaning: use omission/fail. Search whole pair before claiming omission. Do not invent required defaults or reject intentional style. Inspect the complete planned scope for each check. The server always attaches its mandatory anchors as actual evidence. citation_ids are OPTIONAL supplementary actual evidence IDs; you need not repeat server anchors. Never supply generated quote fields. evidence is a short specific explanation. equivalent/pass/none; ambiguity/unverified/major; actual errors fail/major or critical. All checks mandatory. DECISION CONTRACT: Return equivalent/pass/none for a valid authorized condition, never addition/pass. For review1 overall fail, repairability is within_approved only if all failures are fixable without changing selected intent, otherwise needs_new_intent. For overall pass or unverified, repairability MUST be not_applicable. For review2 it MUST always be not_applicable; there is no further repair call. The review_stage field identifies the stage. Do not label a successful output repairable merely because it could be improved. Do not use prior verdicts as answers.''',
 'english_translator':'''Translate the FINAL reviewed SourcePair units, NOT the initial requirements. One E unit per U: name units E1,E2,...; source_unit_id points to the corresponding U. Output order MUST contain the E IDs, NEVER U IDs. Preserve the source ordering through the E-to-U mapping and preserve polarity. Example source order [U1,U2] -> English order [E1,E2], with E1.source_unit_id=U1 and E2.source_unit_id=U2. Natural English allowed within each unit; preserve actor, count, scope, qualifiers, exclusions, spatial/temporal relations and style. Do not improve/repair/add quality tags or camera. English pair is exact newline joins of E units by polarity. Empty negative stays empty. status translated with no uncertainties, or unverified with specific uncertainties when meaning cannot be resolved. Never silently resolve ambiguous meaning.''',
 'equivalence_reviewer':'''Compare actual SourcePair and EnglishPair in BOTH directions. TF checks all original U meaning in the English whole pair; TB checks every English meaning comes from original. Mapping is a hint, inspect all actual text. Equivalent translation, synonyms and reordering are valid. Existing translation may omit part of meaning; missing literal Korean words is not omission. Check actor/count/polarity/scope/qualifiers/style/spatial/temporal relations and English readability. Do not translate again or repair. Inspect every planned anchor. The server always attaches mandatory anchors; citation_ids are optional supplementary actual IDs, not a restatement requirement. No quote fields. Return short specific evidence. equivalent/pass/none, ambiguity/unverified/major, actual errors fail/major or critical. Uncertainty blocks final output. repairability not_applicable.'''
}

def enum(values):return {'type':'string','enum':list(values)}
def ident(pattern):return {'type':'string','pattern':pattern}
def schema(stage,binding,purpose,ids,plan=None,source_korean=False):
    props={'binding_sha256':{'type':'string','const':binding}}
    polarity=enum(['positive','negative'])
    if stage=='enhance':
        def requirement(prefix,origin):
            return obj({'id':ident('^'+prefix+'[1-9][0-9]*$'),'text':string(1500),'polarity':polarity,
                        'origin':{'type':'string','const':origin},'original_refs':array(ident('^O[1-9][0-9]*$'),maximum=20),
                        'reason':string(1000),'depends_on':array(ident('^[RP][1-9][0-9]*$'),maximum=32),
                        'conflicts_with':array(ident('^[RP][1-9][0-9]*$'),maximum=32)})
        props.update(intent_summary=string(2000),requirements=array(requirement('R','explicit'),1,20),
                     proposals=array(requirement('P','proposal'),0,12),unspecified=array(string(1000),maximum=20),
                     questions=array(string(1000),maximum=10))
        if source_korean:props['intent_summary']['pattern']='[\\s\\S]*[가-힣][\\s\\S]*'
    elif stage in ('compose','refine','translate'):
        translating=stage=='translate'
        english_ids=['E'+str(i+1) for i in range(len(ids))] if translating else []
        unit={'id':enum(english_ids) if translating else ident('^U[1-9][0-9]*$'), 'text':string(3000),'polarity':polarity}
        if translating:unit['source_unit_id']=enum(ids)
        else:unit['requirement_refs']=array(enum(ids),1,32)
        props.update(positive=string(9000,0),negative=string(9000,0),purpose={'type':'string','const':purpose},
                     units=array(obj(unit),len(ids) if translating else 1,len(ids) if translating else 40),
                     order=array(enum(english_ids) if translating else ident('^U[1-9][0-9]*$'),len(ids) if translating else 1,len(ids) if translating else 40))
        if translating:props.update(language={'type':'string','const':'en'},status=enum(['translated','unverified']),uncertainties=array(string(1000),maximum=20))
        else:props.update(status=enum(['rewritten','needs_new_intent']),reason=string(1500,0))
    else:
        if not plan or [p['id'] for p in plan]!=ids:raise ContractError('검토 계획 오류')
        verdict=enum(['pass','fail','unverified'])
        allowed=list(dict.fromkeys(i for p in plan for i in p['allowed_ids']))
        def check_branch(decision,findings,severities):
            return obj({'id':enum(ids),'verdict':{'type':'string','const':decision},'evidence':string(1500),
                        'citation_ids':array(enum(allowed),0,len(allowed)),
                        'finding':enum(findings),'severity':enum(severities)})
        check={'anyOf':[check_branch('pass',['equivalent'],['none']),
                        check_branch('fail',['addition','omission','contradiction','polarity_change','scope_change','quality_defect'],['major','critical']),
                        check_branch('unverified',['ambiguity'],['major'])]}
        props.update(verdict=verdict,summary=string(1500),issues=array(string(1500),maximum=100),
                     repairability=enum(['within_approved','needs_new_intent','not_applicable'] if stage=='review1' else ['not_applicable']),checks=array(check,len(ids),len(ids)))
    return obj(props)

def segments(original):
    return [{'id':'O'+str(i//200+1),'text':original[i:i+200]} for i in range(0,len(original),200)]

def unique(values,code):
    if len(set(values))!=len(values):raise GroundingError(code)

def selected(candidate,selection,allow_conflicts=False):
    if not isinstance(selection,list) or any(not isinstance(i,str) for i in selection):raise ContractError('제안 선택 형식 오류')
    unique(selection,'proposal_selection')
    proposals={r['id']:r for r in candidate['proposals']}
    if not set(selection)<=set(proposals):raise GroundingError('proposal_selection')
    items=candidate['requirements']+[r for r in candidate['proposals'] if r['id'] in selection]
    chosen={r['id'] for r in items}
    for r in items:
        if not set(r['depends_on'])<=chosen or (not allow_conflicts and set(r['conflicts_with'])&chosen):raise GroundingError('proposal_dependency_or_conflict')
    return {'requirements':items,'intent_summary':candidate['intent_summary']}

def assembled(value):
    units=value['units'];by={u['id']:u for u in units};order=value['order']
    unique([u['id'] for u in units],'unit_coverage')
    if len(order)!=len(by) or set(order)!=set(by):raise GroundingError('unit_coverage')
    expected={p:'\n'.join(by[i]['text'] for i in order if by[i]['polarity']==p) for p in ('positive','negative')}
    # Formatting may vary; keep word boundaries and every non-whitespace
    # character intact. Do not rewrite the provider response or its artifact.
    if any(value[p].split()!=expected[p].split() for p in expected):raise GroundingError('unit_assembly')
    if sum(len(v) for v in expected.values())>9000 or sum(len(value[p]) for p in expected)>9000:raise GroundingError('pair_limit')
    return by

def review_context(context,stage):
    source=context['source_pair']['units']
    if stage=='review3':
        target=context['english_pair']['units'];left=source
        prefix,back,group='TF:','TB:','TG:'
        names=['polarity','relations','scope','english','consistency']
    else:
        left=context['approved_intent']['requirements'];target=source
        prefix,back,group='F:','B:','G:'
        names=['original_preservation','polarity','contradictions','relations','purpose','clarity']
    items=context['original_segments']+left+target
    # Original, requirement, U and E namespaces are disjoint.
    allowed=[r['id'] for r in items];unique(allowed,'evidence_namespace')
    plan=[{'id':prefix+r['id'],'anchors':[r['id']],'allowed_ids':allowed} for r in left]
    plan +=[{'id':back+r['id'],'anchors':[r['id']],'allowed_ids':allowed} for r in target]
    plan +=[{'id':group+n,'anchors':allowed,'allowed_ids':allowed} for n in names]
    return items,plan

def cited_evidence(value,context):
    items={r['id']:r for r in context['review_items']}
    plans={p['id']:p for p in context['review_checks']}
    # Required scope is server-owned; the model supplies supplementary refs.
    # Both sources remain distinguishable in the saved report/request.
    return {c['id']:[dict(items[i]) for i in dict.fromkeys(plans[c['id']]['anchors']+c['citation_ids'])] for c in value['checks']}

def review_budget(plan):
    """Bound plan size before spending; an estimate, not a tokenizer guarantee."""
    skeleton={'verdict':'unverified','summary':'','issues':[],'repairability':'not_applicable',
              'checks':[{'id':p['id'],'verdict':'unverified','evidence':'','citation_ids':p['anchors'],
                         'finding':'ambiguity','severity':'major'} for p in plan]}
    estimate=(len(canonical(skeleton))+2)//3+60*len(plan)+512
    # Keep headroom for findings and extra references; no paid truncation retry.
    if len(plan)>24 or sum(len(p['anchors']) for p in plan)>180 or estimate>4800:
        raise GroundingError('review_plan_too_large')
    return estimate

def validate_output(stage,value,spec,ids):
    validate(value,spec)
    if stage.startswith('review'):
        actual=[c['id'] for c in value['checks']]
        if len(actual)!=len(ids) or set(actual)!=set(ids):raise GroundingError('review_coverage')
        expected='fail' if any(c['verdict']=='fail' for c in value['checks']) else 'unverified' if any(c['verdict']=='unverified' for c in value['checks']) else 'pass'
        if value['verdict']!=expected or (expected=='pass' and value['issues']) or (expected!='pass' and not value['issues']):raise GroundingError('review_verdict')

def validate_grounding(stage,value,context):
    if stage=='enhance':
        items=value['requirements']+value['proposals'];by={r['id']:r for r in items}
        unique([r['id'] for r in items],'requirement_coverage')
        originals={r['id'] for r in context['original_segments']}
        for r in items:
            for field in ('original_refs','depends_on','conflicts_with'):unique(r[field],'candidate_reference')
            if not set(r['original_refs'])<=originals or (r['origin']=='explicit' and not r['original_refs']):raise GroundingError('original_reference')
            if not (set(r['depends_on'])|set(r['conflicts_with']))<=set(by) or r['id'] in r['depends_on']+r['conflicts_with']:raise GroundingError('candidate_reference')
            if r['origin']=='explicit' and any(i.startswith('P') for i in r['depends_on']):raise GroundingError('candidate_reference')
        visited=set()
        def visit(i,path):
            if i in path:raise GroundingError('candidate_cycle')
            if i in visited:return
            for dep in by[i]['depends_on']:visit(dep,path|{i})
            visited.add(i)
        for i in by:visit(i,set())
        selected(value,[],allow_conflicts=bool(value['questions']))
        return
    if stage in ('compose','refine'):
        by=assembled(value);requirements={r['id'] for r in context['approved_intent']['requirements']}
        covered=set()
        for u in by.values():
            unique(u['requirement_refs'],'requirement_coverage')
            if not set(u['requirement_refs'])<=requirements:raise GroundingError('unapproved_reference')
            covered.update(u['requirement_refs'])
        if covered!=requirements:raise GroundingError('requirement_coverage')
        if value['status']=='needs_new_intent':
            if stage!='refine' or not value['reason'] or any(value[k]!=context['source_pair'][k] for k in ('units','order','positive','negative')):raise GroundingError('repair_contract')
        return
    if stage=='translate':
        assembled(value);src={u['id']:u for u in context['source_pair']['units']}
        refs=[u['source_unit_id'] for u in value['units']]
        if len(refs)!=len(src) or set(refs)!=set(src):raise GroundingError('translation_coverage')
        by={u['id']:u for u in value['units']}
        if [by[i]['source_unit_id'] for i in value['order']]!=context['source_pair']['order']:raise GroundingError('translation_order')
        if any(u['polarity']!=src[u['source_unit_id']]['polarity'] for u in value['units']):raise GroundingError('translation_polarity')
        if (value['status']=='translated')!= (not value['uncertainties']):raise GroundingError('translation_uncertainty')
        return
    plans={p['id']:p for p in context['review_checks']}
    for c in value['checks']:
        refs=c['citation_ids'];p=plans[c['id']];unique(refs,'review_evidence_conflict')
        if not set(refs)<=set(p['allowed_ids']) or not set(p['anchors'])<=set(p['allowed_ids']):raise GroundingError('review_evidence_conflict')
        expected='pass' if c['finding']=='equivalent' else 'unverified' if c['finding']=='ambiguity' else 'fail'
        if c['verdict']!=expected or (expected=='pass')!=(c['severity']=='none'):raise GroundingError('review_evidence_conflict')
    repair=value['repairability']
    repair_needed=stage=='review1' and value['verdict']=='fail'
    if repair_needed and repair not in ('within_approved','needs_new_intent'):raise GroundingError('review_repairability')
    if not repair_needed and repair!='not_applicable':raise GroundingError('review_repairability')

def validate_source_language(stage,value,original):
    if not re.search('[가-힣]',original):return
    fields=[]
    if stage=='enhance':fields=[value['intent_summary'],'\n'.join(r['text'] for r in value['requirements'])]
    if stage in ('compose','refine'):fields=[v for v in (value['positive'],value['negative']) if v]
    if any(not re.search('[가-힣]',v) for v in fields):raise ContractError('번역 전 한국어를 보존하세요.')
