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

ROLES['intent_enhancer']+=''' QUESTION DISCIPLINE: questions is a blocking conflict channel, not an interview or a list of optional preferences. Use questions=[] for a coherent request that can be drafted now. Unspecified style, exact identity/name/location, weather, camera choice, framing or duration alone are NOT blocking ambiguities. Put missing optional preferences in unspecified, and choose compatible proposed details for the full draft when useful; the human will approve or reject those actual bodies. Ask a question ONLY for mutually incompatible explicit original requirements that cannot be jointly satisfied. State the exact conflicting original clauses in that question. Do not ask whether the user wants additional specificity, references or customization. A short topic is a reason to develop a coherent proposal, not to prevent approval with a preference question.'''

# Replace the earlier compact negative-length suggestion, rather than giving
# the model two conflicting length targets. These remain guidance, not quotas.
ROLES['intent_enhancer']=ROLES['intent_enhancer'].replace(
    '25-70 negative when appropriate to a sparse topic',
    '60-120 English-equivalent negative words for a sufficiently rich scene')
ROLES['intent_enhancer']+=''' DETAILED NEGATIVE DRAFTING: Write a self-contained, fluent description of observable unwanted phenomena specific to this scene. Prefer descriptive clauses or semicolon-separated phrases over a generic tag dump such as bad anatomy, low quality, bad perspective. Identify the affected feature and HOW it can fail: for example, rather than distorted geometry, describe window rows drifting out of alignment, beams penetrating solid walls or the roof silhouette changing between frames when these are relevant. Select a few distinct, useful failure groups; do not mechanically apply every category or duplicate synonyms. For structures consider coherent geometry/proportions, actual joints and ground contact, repeated components, perspective, material surfaces and consistent light only where relevant. For a person/character consider the intended design, limb/joint and object-contact coherence, garment separation, facial features and expression stability where appropriate to that subject. Never impose human anatomy on a deliberately nonhuman design. For video also consider unintended frame-to-frame identity/shape changes, texture crawling, accidental flicker, motion discontinuities, object teleportation or unwanted camera jitter only as appropriate to the proposed shot. For image do not add temporal frame/flicker/motion-sequence requirements. Match the approved-intent direction of the POSITIVE draft: a moving camera does not justify banning all camera motion; dramatic perspective, intentional grain, blur, stylized anatomy, surreal construction, captions or logos must remain allowed when requested. Do not add unrelated people/hands/buildings or model-specific weights/options. Use the length suggestion only if meaningful distinctions warrant it; an intentionally minimal brief or concise user request stays concise. A detailed negative names excluded appearances directly, without double negation. All newly proposed exclusions belong in the visible initial negative body and important additions in the existing proposal explanations before human approval. Do not put a blanket avoid everything sentence or a guarantee of perfect generation.'''
ROLES['polarity_writer']+=''' NEGATIVE DETAIL RETENTION: Preserve each distinct unwanted phenomenon, its affected feature and its limiting qualifiers from the approved negative body. You may organize and improve fluency without reducing detailed clauses to generic quality labels or inventing additional exclusions. Do not use the new drafting length suggestion to expand an already approved concise negative. More detail that changes approved meaning needs a new intent approval, not silent enrichment during compose/refine.'''
ROLES['english_translator']+=''' NEGATIVE DETAIL TRANSLATION: Carry over every approved negative phenomenon, affected feature and scope/temporal qualifier in natural English. Do not compress concrete descriptions into broad tags, add stock negative terms or increase the list of prohibited effects. Preserve intentional styling and exactly the source exclusion scope.'''

# A richer positive is an initial proposal, never permission to expand an
# already approved body. Word ranges are advisory, not validation criteria.
ROLES['intent_enhancer']=ROLES['intent_enhancer'].replace(
    '80-160 English-equivalent positive words',
    '160-260 English-equivalent positive words for a sufficiently rich scene')
ROLES['intent_enhancer']+=''' DETAILED POSITIVE DRAFTING: Turn a short topic into a complete, readable scene proposal, not a restatement or a list of quality adjectives. Describe concrete visible features and their relationships: what the main subject looks like, what it is doing or how it is arranged, where it sits relative to foreground/background, how framing directs attention, and how relevant light, color, material or surface treatment make that subject readable. Select details that support one coherent direction; do not mechanically enumerate every category. For structures describe the relevant silhouette, arrangement and connections of architectural parts, ground contact, scale cues and material response to light rather than merely beautiful detailed architecture. For people/characters describe the intended design, expression, pose, weight/contact and garment response only as relevant; preserve stylized or nonhuman forms rather than forcing human anatomy. Do not import unrelated subjects or all vocabulary from the reference library. For video describe a coherent action progression and its observable transitions when useful, how a chosen camera movement or fixed viewpoint relates to the action, and continuity of identity, geometry and spatial relationships where appropriate. A static video need not acquire action, cuts or moving camera. For an image describe one legible instant and spatial composition, without inventing a before/after sequence, cuts or frame-to-frame requirements unless explicitly requested as a multi-panel composition. Choose compatible proposed details when the topic leaves room, while keeping every explicit count, color, style, action, camera constraint and exclusion. Do not invent named identities, mandatory durations, exact lens settings, resolution, aspect ratio or model-specific syntax to fill space. Avoid contradictory alternatives, synonyms and generic claims of perfect quality. An explicitly concise or minimal request stays concise; the length range is optional guidance, not a target to pad or a review threshold. Important creative choices must appear in the visible initial positive body and existing proposal explanations so the human can approve both complete bodies together. Keep the positive and negative mutually consistent: intended blur, grain, camera motion, stylization or surreal geometry must not be prohibited by stock negatives. No hidden additions after human approval.'''
ROLES['polarity_writer']+=''' POSITIVE DETAIL RETENTION: Preserve every distinct approved subject feature, action/pose, spatial relationship, material/light/style description, framing choice and applicable temporal qualifier. Improve flow without collapsing concrete clauses into generic quality labels, broadening their scope or inventing new scene conditions. Do not use the richer initial-drafting guidance to expand an already approved short positive. A change of meaning requires new intent approval rather than silent enrichment in compose/refine.'''
ROLES['english_translator']+=''' POSITIVE DETAIL TRANSLATION: Express all approved positive details and their relationships in fluent English, including who/what performs an action, spatial placement, material/light interaction and applicable action/camera timing. Preserve qualifiers, counts, style and intended effects without summarizing them into quality tags, dropping clauses or adding cinematic embellishments. Translate the approved scene rather than redesigning it.'''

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
