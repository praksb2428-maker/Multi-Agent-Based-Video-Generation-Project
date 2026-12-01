"""Complete positive/negative draft with one approval of both exact bodies."""
import copy
from src import prompt_contract4 as base
from src.prompt_agents import obj,string,array
from src.harness_contracts import ContractError

CONTRACT_VERSION=5
COMMON=base.COMMON
STAGE_ROLES=base.STAGE_ROLES
GroundingError=base.GroundingError
segments=base.segments
review_context=base.review_context
review_budget=base.review_budget
cited_evidence=base.cited_evidence
selected=base.selected  # Legacy read-only snapshots.
ROLES=copy.deepcopy(base.ROLES)
ROLES['intent_enhancer']='''Create a COMPLETE, coherent Positive and Negative prompt draft from the user's topic, BEFORE human approval. Return both finished source-language bodies together in draft, not optional choices. Preserve all original facts; enrich the topic with a consistent visual direction and relevant scene-specific exclusions. Explain new creative choices in proposals, with polarity, origin proposal and reasons, so the user sees what was added. Original requirements have R IDs, creative expansion P IDs. draft units U1.. must reference every R/P condition, and every unit must reference valid conditions. Build ONE mutually compatible direction, not alternatives. draft positive/negative are the units assembled by order/polarity (whitespace variations allowed). Both bodies MUST be nonempty. Compose fluent complete descriptions, not labels, fragments or generic quality slogans. For a sparse topic, include composition/action, scene/light and appropriate image or video expression, plus meaningful excluded failure modes. Do not invent named identities or contradict original conditions. Image: one instant/viewpoint unless explicitly multi-panel. Video: coherent action flow, camera behavior and continuity. Respect intentional distortion/glitch. Negative units name excluded phenomena without double negation. Proposals are already incorporated in this draft, not items the user must select. The user approves BOTH entire bodies once; do not claim approval. Keep questions for unresolved contradictions; questions prevent approval. No extra enhanced_prompt field. Draft status rewritten, reason empty or a short drafting note.'''
ROLES['polarity_writer']='''Polish the COMPLETE USER-APPROVED DRAFT pair into final source-language Positive/Negative. approved_intent.requirements represents ALL meaning of the exact full draft units the user read and approved. approved_draft contains the exact bodies. Preserve both polarities, every visual/action/quality/exclusion detail and the richness of the approved draft. You may improve fluency, group related clauses and remove repetition without adding new scene conditions or omitting meaning. Keep both positive and negative nonempty. Do not revert to the original short topic or drop approved creative expansions. Each generated U unit cites approved requirement IDs; all are covered. Follow the usual unit/order/body assembly contract. On refine fix only reported errors inside approved meaning; if new intent is required return needs_new_intent with the unchanged source pair and reason.'''
ROLES['precision_reviewer']=base.ROLES['precision_reviewer']+''' In contract5 the approved baseline is the FULL DRAFT pair, including its approved expansions and negative exclusions, not just the short topic. Check that polishing has not shrunk or changed that approved meaning. Original preservation still checks original user facts; compatible approved creative additions are valid.'''

def schema(stage,binding,purpose,ids,plan=None,source_korean=False):
    spec=base.schema(stage,binding,purpose,ids,plan,source_korean)
    if stage=='enhance':
        draft=obj({'purpose':{'type':'string','const':purpose},
                   'positive':string(9000),'negative':string(9000),
                   'units':array(obj({'id':base.ident('^U[1-9][0-9]*$'),'text':string(3000),
                                      'polarity':base.enum(['positive','negative']),
                                      'requirement_refs':array(base.ident('^[RP][1-9][0-9]*$'),1,32)}),2,8),
                   'order':array(base.ident('^U[1-9][0-9]*$'),2,8),
                   'status':{'type':'string','const':'rewritten'},'reason':string(1500,0)})
        spec['properties']['draft']=draft;spec['required'].append('draft')
    elif stage in ('compose','refine','translate'):
        for field in ('positive','negative'):spec['properties'][field]['minLength']=1
    return spec

def approved_intent(candidate):
    draft=candidate['draft'];by={u['id']:u for u in draft['units']}
    return {'intent_summary':candidate['intent_summary'],
            'requirements':[{'id':'R'+str(n+1),'text':by[i]['text'],'polarity':by[i]['polarity'],
                             'origin':'approved_draft','draft_unit_id':i} for n,i in enumerate(draft['order'])]}

def validate_output(stage,value,spec,ids):
    base.validate_output(stage,value,spec,ids)

def validate_grounding(stage,value,context):
    base.validate_grounding(stage,value,context)
    if stage=='enhance':
        all_ids=[r['id'] for r in value['proposals']]
        all_intent=base.selected(value,all_ids,allow_conflicts=bool(value['questions']))
        base.validate_grounding('compose',value['draft'],{'approved_intent':all_intent})
        if not value['draft']['positive'].strip() or not value['draft']['negative'].strip():raise GroundingError('complete_pair_required')
        # Prevent a paid later-stage failure when this full draft cannot fit reviews.
        preview={'original_segments':context['original_segments'],'approved_intent':approved_intent(value),'source_pair':value['draft']}
        _,plan=base.review_context(preview,'review1');base.review_budget(plan)
    elif stage in ('compose','refine','translate'):
        if not value['positive'].strip() or not value['negative'].strip():raise GroundingError('complete_pair_required')

def validate_source_language(stage,value,original):
    base.validate_source_language(stage,value,original)
    if stage=='enhance':base.validate_source_language('compose',value['draft'],original)
