"""Full draft approval; initial structure derives from exact visible bodies."""
import copy
from src import prompt_contract4 as common
from src import prompt_contract5 as previous
from src.prompt_agents import obj,string

CONTRACT_VERSION=6
COMMON=previous.COMMON
STAGE_ROLES=previous.STAGE_ROLES
GroundingError=previous.GroundingError
segments=previous.segments
selected=previous.selected
review_context=previous.review_context
review_budget=previous.review_budget
cited_evidence=previous.cited_evidence
ROLES=copy.deepcopy(previous.ROLES)
ROLES['intent_enhancer']='''Write a COMPLETE, fluent Positive and Negative prompt draft from the user's topic before human approval. The ONLY fields inside draft are purpose, positive and negative. Do NOT output units, order, IDs, references, status or reason inside draft: the server creates structural metadata from the two exact bodies. Both bodies must be nonempty. Original requirements R preserve every explicit fact. Proposals P are explanatory notes about creative choices already present in the visible draft, NOT independent selectable or hidden conditions. The user approves the complete two bodies together once. Preserve the original while creating one coherent, sufficiently detailed visual direction: subject/action, readable composition, appropriate scene/light/style, and for video action progression/camera/continuity when relevant. Avoid merely restating the topic or listing vague quality tags. Include meaningful scene-specific excluded failure modes in the negative, described as excluded phenomena without double negation. Respect intentional distortion/glitch/noise and explicit style; never contradict fixed counts, motion, composition or exclusions. Do not invent named identities. Image means one instant/viewpoint unless multi-panel was explicitly requested; video may describe coherent temporal development. Use roughly 80-160 English-equivalent positive words and 25-70 negative when appropriate to a sparse topic, not as a forced quota or filler. Keep source-language output, only translator converts to English later. Explain important additions in proposals so they can be assessed alongside the full visible bodies. Questions identify unresolved original contradictions and prevent approval. Never claim human approval.'''

def schema(stage,binding,purpose,ids,plan=None,source_korean=False):
    spec=previous.schema(stage,binding,purpose,ids,plan,source_korean)
    if stage=='enhance':
        spec['properties']['draft']=obj({'purpose':{'type':'string','const':purpose},
                                         'positive':string(9000),'negative':string(9000)})
    return spec

def draft_pair(candidate):
    draft=candidate['draft']
    # No model metadata is repaired or guessed: both exact visible bodies are
    # the only authoritative draft text. Original response remains immutable.
    return {'purpose':draft['purpose'],'positive':draft['positive'],'negative':draft['negative'],
            'units':[{'id':'U1','text':draft['positive'],'polarity':'positive'},
                     {'id':'U2','text':draft['negative'],'polarity':'negative'}],
            'order':['U1','U2'],'status':'rewritten','reason':''}

def approved_intent(candidate):
    pair=draft_pair(candidate)
    return {'intent_summary':candidate['intent_summary'],
            'requirements':[{'id':'R'+str(i+1),'text':u['text'],'polarity':u['polarity'],
                             'origin':'approved_draft','draft_unit_id':u['id']} for i,u in enumerate(pair['units'])]}

def validate_output(stage,value,spec,ids):
    common.validate_output(stage,value,spec,ids)

def validate_grounding(stage,value,context):
    if stage!='enhance':return previous.validate_grounding(stage,value,context)
    common.validate_grounding(stage,value,context)
    draft=value['draft']
    if not draft['positive'].strip() or not draft['negative'].strip():raise GroundingError('complete_pair_required')
    if len(draft['positive'])+len(draft['negative'])>9000:raise GroundingError('pair_limit')
    # Metadata is explanatory; still reject contradictory or dangling graph IDs.
    common.selected(value,[r['id'] for r in value['proposals']],allow_conflicts=bool(value['questions']))
    preview={'original_segments':context['original_segments'],'approved_intent':approved_intent(value),'source_pair':draft_pair(value)}
    _,plan=review_context(preview,'review1');review_budget(plan)

def validate_source_language(stage,value,original):
    common.validate_source_language(stage,value,original)
    if stage=='enhance':common.validate_source_language('compose',value['draft'],original)
