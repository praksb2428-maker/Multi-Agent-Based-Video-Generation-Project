import copy
import json
from pathlib import Path
import secrets
import shutil
import tempfile
import unittest
from unittest.mock import patch

from src.harness_contracts import digest
from src.prompt_references import LIBRARY, ReferenceLibraryError, build_profile
from tests import test_prompt_pipeline as fixtures


class ReferenceSelectionTests(unittest.TestCase):
    def by_id(self, brief, purpose='image'):
        return {s['id']: s for s in build_profile(brief, purpose)['sources']}

    def test_2d_subject_uses_anime_with_only_light_common_human_pose(self):
        refs = self.by_id('2D 소녀 캐릭터가 의자에 앉아 있다')
        self.assertEqual(refs['anime_2d']['priority'], 3)
        self.assertEqual(refs['anime_2d']['strength'], 'strong')
        self.assertIn('Visual treatment', refs['anime_2d']['positive_sections'])
        people = refs['people']
        self.assertEqual((people['priority'], people['strength']), (1, 'light'))
        self.assertEqual(set(people['positive_sections']), {'Pose'})
        self.assertNotIn('skin pores', json.dumps(people))
        self.assertNotIn('anime', people['negative_vocabulary'])

    def test_photo_portrait_uses_people_and_never_anime_style(self):
        refs = self.by_id('자연광 아래 남성 인물 실사 사진')
        self.assertEqual(set(refs), {'people'})
        self.assertTrue(refs['people']['style_specific'])
        self.assertIn('Photography', refs['people']['positive_sections'])

    def test_illustrated_architecture_uses_geometry_without_photographic_intro(self):
        refs = self.by_id('수채화 일러스트로 그린 건축물')
        self.assertEqual(set(refs), {'architecture'})
        self.assertFalse(refs['architecture']['style_specific'])
        self.assertIn('Structure', refs['architecture']['positive_sections'])
        self.assertNotIn('Photography', refs['architecture']['positive_sections'])
        self.assertNotIn('introduction', refs['architecture']['positive_sections'])
        self.assertNotIn('cartoon', refs['architecture']['negative_vocabulary'])

    def test_mixed_styles_do_not_send_blanket_opposite_style_bans(self):
        refs = self.by_id('실사 건물 배경 앞의 2D 소녀 캐릭터')
        self.assertEqual(set(refs), {'architecture', 'people', 'anime_2d'})
        for source in refs.values():
            self.assertFalse(source['style_specific'])
            self.assertNotIn('introduction', source['positive_sections'])
            self.assertNotIn('anime', source['negative_vocabulary'])
            self.assertNotIn('photorealistic rendering', source['negative_vocabulary'])

    def test_generic_animation_does_not_force_a_two_dimensional_style(self):
        refs = self.by_id('애니메이션 캐릭터가 걸어가는 영상', 'video')
        self.assertFalse(refs['anime_2d']['style_specific'])
        self.assertNotIn('Visual treatment', refs['anime_2d']['positive_sections'])

    def test_unrelated_subject_does_not_receive_human_or_building_vocabulary(self):
        self.assertEqual(self.by_id('흰 접시 위에 놓인 사과 제품 사진'), {})
        self.assertEqual(self.by_id('사람의 다리 자세'), self.by_id('사람의 자세'))

    def test_explicit_three_dimensional_character_does_not_receive_anime_style(self):
        self.assertEqual(self.by_id('3D rendered robot character'), {})

    def test_dimensional_style_followed_by_korean_needs_no_space(self):
        self.assertTrue(self.by_id('2D캐릭터')['anime_2d']['style_specific'])
        self.assertEqual(self.by_id('3D캐릭터'), {})

    def test_simple_negated_styles_and_subjects_are_not_routed_as_positive_hints(self):
        for brief in ['만화 말고 실사 사람 사진', 'not anime, photorealistic human portrait']:
            refs = self.by_id(brief)
            self.assertEqual(set(refs), {'people'})
            self.assertTrue(refs['people']['style_specific'])
        self.assertEqual(set(self.by_id('사람 없이 건축물 실사 사진')), {'architecture'})

    def test_both_purposes_preserve_the_same_source_but_bind_the_purpose(self):
        image = build_profile('2D 캐릭터', 'image')
        video = build_profile('2D 캐릭터', 'video')
        self.assertEqual(image['sources'], video['sources'])
        self.assertNotEqual(digest(image), digest(video))

    def test_missing_modified_or_malformed_reference_fails_before_model_use(self):
        with tempfile.TemporaryDirectory() as temp:
            library = Path(temp) / 'refs'
            shutil.copytree(LIBRARY, library)
            source = library / 'people.txt'
            source.write_bytes(source.read_bytes() + b'changed')
            with self.assertRaises(ReferenceLibraryError):
                build_profile('인물', 'image', library)
            source.unlink()
            with self.assertRaises(ReferenceLibraryError):
                build_profile('인물', 'image', library)
            (library / 'manifest.json').write_text('{}', encoding='utf-8')
            with self.assertRaises(ReferenceLibraryError):
                build_profile('인물', 'image', library)


class ReferencePipelineTests(unittest.TestCase):
    setUp = fixtures.PipelineTests.setUp
    approve = fixtures.PipelineTests.approve

    def body(self):
        return {'action_id': secrets.token_hex(16), 'brief': '2D 소녀 캐릭터가 의자에 앉아 있다',
                'purpose': 'video', 'authorized': True}

    def test_reference_snapshot_reaches_real_request_contract_and_only_first_call(self):
        run = fixtures.settled(self.service, self.service.pipeline.create(self.body())['id'])
        request = self.client.calls[0]
        library = request['context']['reference_library']
        self.assertEqual(library['sources'][0]['id'], 'anime_2d')
        self.assertIn('Visual treatment', library['sources'][0]['positive_sections'])
        self.assertEqual(library['purpose'], 'video')
        self.assertEqual(request['binding_sha256'], digest({'stage': 'enhance', 'context': request['context']}))
        self.assertIn('reference_library is descriptive vocabulary', request['instructions'])
        self.assertEqual(run['state'], 'awaiting_approval')
        self.assertEqual(len(self.client.calls), 1)
        self.assertEqual(run['enhancement_references']['sources'][0]['strength'], 'strong')
        self.assertNotIn('positive_sections', run['enhancement_references']['sources'][0])
        done = self.approve(run)
        self.assertEqual(done['state'], 'completed')
        self.assertEqual(len(self.client.calls), 6)
        self.assertTrue(all('reference_library' not in req['context'] for req in self.client.calls[1:]))

    def test_file_reload_or_replayed_create_cannot_change_existing_reference_snapshot(self):
        body = self.body()
        with patch.object(self.service.pipeline, 'enqueue'):
            run = self.service.pipeline.create(body)
        before = self.service.pipeline.context(self.service.store.load(run['id']), 'enhance')
        with patch('src.prompt_pipeline.build_profile', side_effect=ReferenceLibraryError('changed')) as loader:
            self.assertEqual(self.service.pipeline.create(body)['id'], run['id'])
            self.assertEqual(self.service.pipeline.context(self.service.store.load(run['id']), 'enhance'), before)
            loader.assert_not_called()

    def test_changed_snapshot_blocks_without_an_api_call(self):
        with patch.object(self.service.pipeline, 'enqueue'):
            run = self.service.pipeline.create(self.body())
        with self.service.store.locked(run['id']):
            state = self.service.store.load(run['id'])
            state['reference_profile']['sources'][0]['priority'] = 0
            self.service.store.commit(state, 'synthetic_reference_change')
        self.assertFalse(self.service.pipeline._step(run['id']))
        self.assertEqual(self.service.get(run['id'])['issue'], 'reference_profile_invalid')
        self.assertEqual(self.client.calls, [])

    def test_invalid_library_does_not_create_or_send_a_partial_run(self):
        with patch('src.prompt_pipeline.build_profile', side_effect=ReferenceLibraryError('missing')):
            with self.assertRaises(ReferenceLibraryError):
                self.service.pipeline.create(self.body())
        self.assertEqual(self.client.calls, [])
        self.assertEqual([p for p in self.service.store.root.iterdir() if len(p.name) == 32], [])

    def test_partial_or_null_reference_snapshot_blocks_without_model_calls(self):
        for field, remove in [('reference_profile', True), ('reference_profile', False),
                              ('reference_sha256', True), ('reference_sha256', False)]:
            with self.subTest(field=field, remove=remove):
                with patch.object(self.service.pipeline, 'enqueue'):
                    run = self.service.pipeline.create(self.body())
                with self.service.store.locked(run['id']):
                    state = self.service.store.load(run['id'])
                    if remove:
                        del state[field]
                    else:
                        state[field] = None
                    self.service.store.commit(state, 'synthetic_partial_reference_change')
                self.assertFalse(self.service.pipeline._step(run['id']))
                self.assertEqual(self.service.get(run['id'])['issue'], 'reference_profile_invalid')
        self.assertEqual(self.client.calls, [])

    def test_existing_contract6_record_without_references_keeps_its_original_context(self):
        with patch.object(self.service.pipeline, 'enqueue'):
            run = self.service.pipeline.create(self.body())
        state = copy.deepcopy(self.service.store.load(run['id']))
        del state['reference_profile']; del state['reference_sha256']
        context, _ = self.service.pipeline.context(state, 'enhance')
        self.assertNotIn('reference_library', context)


if __name__ == '__main__':
    unittest.main()
