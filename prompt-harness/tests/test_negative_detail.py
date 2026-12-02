import unittest

from tests import test_prompt_pipeline as fixtures


class NegativeDetailFlowTests(unittest.TestCase):
    setUp = fixtures.PipelineTests.setUp
    start = fixtures.PipelineTests.start
    body = fixtures.PipelineTests.body
    approve = fixtures.PipelineTests.approve

    def test_detailed_negative_survives_approval_polishing_translation_and_export(self):
        negative = ('교량의 기둥이 상판을 뚫고 나오거나 지면과 분리되어 떠 있는 모습, '
                    '아치가 갑자기 꺾이거나 좌우 구조의 비율이 이유 없이 달라지는 모습, '
                    '석재 줄눈이 늘어나고 표면 무늬가 프레임마다 미끄러지는 현상, '
                    '동일한 난간 부재의 크기와 간격이 제각각이거나 접합부가 끊어진 모습, '
                    '카메라가 이동하는 동안 구조물의 윤곽이 출렁이거나 부재가 순간적으로 사라지는 현상, '
                    '원래 의도하지 않은 노출 깜박임과 장면의 공간 관계가 갑자기 뒤집히는 현상.')
        english = ('Piers penetrating the deck or floating apart from the ground; '
                   'abruptly bent arches or unjustified changes in structural proportions; '
                   'stretched stone joints and surface textures crawling between frames; '
                   'unevenly sized or spaced railing components and disconnected joints; '
                   'wavering structural silhouettes or briefly disappearing components during camera movement; '
                   'unintended exposure flicker and sudden reversals of spatial relationships.')
        original = self.client.execute

        def execute(request):
            value, receipt = original(request)
            if request['stage'] == 'enhance':
                value['draft']['negative'] = negative
            elif request['stage'] == 'translate':
                for unit in value['units']:
                    if unit['polarity'] == 'negative':
                        unit['text'] = english
                value['negative'] = english
            return value, receipt

        self.client.execute = execute
        draft = self.start('video')
        self.assertEqual(draft['state'], 'awaiting_approval')
        self.assertEqual(len(self.client.calls), 1)
        self.assertEqual(draft['outputs']['enhance']['value']['draft']['negative'], negative)
        result = self.approve(draft)
        self.assertEqual(result['state'], 'completed')
        self.assertEqual(len(self.client.calls), 6)
        self.assertEqual(self.client.calls[1]['context']['approved_draft']['negative'], negative)
        for stage in ('review1', 'review2', 'translate'):
            request = next(c for c in self.client.calls if c['stage'] == stage)
            self.assertEqual(request['context']['source_pair']['negative'], negative)
        final_review = self.client.calls[-1]['context']
        self.assertEqual(final_review['source_pair']['negative'], negative)
        self.assertEqual(final_review['english_pair']['negative'], english)
        exported = self.service.export(result['id']).decode('utf-8')
        self.assertIn('Negative prompt:\n' + english, exported)


if __name__ == '__main__':
    unittest.main()
