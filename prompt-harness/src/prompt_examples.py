"""Four API-written directions; exactly one human choice before enhancement."""
import copy
from src.harness_contracts import ContractError, digest, text
from src.prompt_agents import obj, string, array, validate
from src.prompt_contract6 import validate_source_language

VERSION = 7
ROLE = '''Generate exactly FOUR distinct, useful scene examples for the user's original topic and selected image/video purpose. Return only examples with title and description under the supplied schema. Write each example in the original language. Preserve all explicit subject counts, identities, style, actions, exclusions and camera constraints. Differentiate compatible composition, setting, light, action treatment or other unspecified choices; do not make contradictory or unrelated alternatives. Each description is a self-contained proposed direction of two to four concise sentences, not a list of generic quality tags. Image describes one readable instant; video describes coherent action/camera/continuity where useful, without forcing cuts or motion on a static request. Do not invent named identities, model flags or fixed technical settings. Keep intentional distortion, nonhuman design and requested text/effects. Do not claim that any example is already chosen or approved, ask preference questions, generate media or invoke tools. The human selects ONE whole example; the other three are not downstream requirements. The full Positive/Negative pair will be proposed and approved separately after that choice.'''
ENHANCEMENT_NOTE = '''The context includes exactly one user-selected scene example. Develop that selected direction, preserving both the original explicit constraints and the selected example's meaning. Do not substitute a different direction or mix unselected examples. Keep the complete Positive and Negative drafts visible for a separate human intent approval; selecting an example is not approval of later added conditions.'''


def schema(binding):
    return obj({'binding_sha256': {'type': 'string', 'const': binding},
                'examples': array(obj({'title': string(80), 'description': string(800)}), 4, 4)})


def validate_examples(value, spec, original):
    validate(value, spec)
    titles = set()
    descriptions = set()
    for example in value['examples']:
        for name in ('title', 'description'):
            text(example[name], 80 if name == 'title' else 800)
        title = ' '.join(example['title'].split()).casefold()
        description = ' '.join(example['description'].split()).casefold()
        if title in titles or description in descriptions:
            raise ContractError('서로 다른 예시 4개가 필요합니다.')
        titles.add(title)
        descriptions.add(description)
        validate_source_language('compose', {'positive': example['title'],
                                             'negative': example['description']}, original)


def candidate(state):
    return digest({'examples_sha256': state['outputs']['examples']['sha256'],
                   'original_sha256': digest(state['brief']),
                   'purpose': state['purpose'], 'identity': state['identity'], 'contract': VERSION})


def selection(state, value, index):
    if type(index) is not int or not 0 <= index < 4:
        raise ContractError('예시 4개 중 하나를 선택하세요.')
    return {'candidate_sha256': candidate(state), 'index': index,
            **copy.deepcopy(value['examples'][index])}


def original(state):
    selected = state.get('selected_example')
    if selected is None:
        return state['brief']
    return (state['brief'] + '\n\n사용자가 선택한 예시:\n' + selected['title'] +
            '\n' + selected['description'])
