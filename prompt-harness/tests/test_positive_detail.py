import unittest

from tests import test_prompt_pipeline as fixtures


class PositiveDetailFlowTests(unittest.TestCase):
    setUp = fixtures.PipelineTests.setUp
    start = fixtures.PipelineTests.start
    body = fixtures.PipelineTests.body
    approve = fixtures.PipelineTests.approve

    def test_detailed_positive_survives_approval_polishing_translation_and_export(self):
        positive = ('대상 하나인 석조 성을 넓은 구도로 보여 준다. '
                    '전경의 길이 중앙 성문으로 이어지고 탑은 성벽 양옆에 배치된다. '
                    '비스듬한 빛이 거친 석재와 줄눈의 깊이를 구분한다. '
                    '카메라가 천천히 접근하며 성문 주변의 재료감이 점차 드러난다. '
                    '접근하는 동안 탑의 비율과 창문의 배열이 유지되고, '
                    '마지막에는 성문과 주변 벽체가 중심인 구도로 이어진다.')
        english = ('Show a single stone castle in a wide composition. '
                   'A foreground path leads to the central gate, with towers on either side of the walls. '
                   'Oblique light distinguishes rough stone surfaces and the depth of the joints. '
                   'The camera approaches slowly, gradually revealing the materials around the gate. '
                   'Tower proportions and window arrangements remain consistent throughout the approach. '
                   'End with the gate and surrounding masonry at the center of the composition.')
        original = self.client.execute

        def execute(request):
            value, receipt = original(request)
            if request['stage'] == 'enhance':
                value['draft']['positive'] = positive
            elif request['stage'] == 'translate':
                for unit in value['units']:
                    if unit['polarity'] == 'positive':
                        unit['text'] = english
                value['positive'] = english
            return value, receipt

        self.client.execute = execute
        draft = self.start('video')
        self.assertEqual(draft['state'], 'awaiting_approval')
        self.assertEqual(len(self.client.calls), 1)
        self.assertEqual(draft['outputs']['enhance']['value']['draft']['positive'], positive)
        result = self.approve(draft)
        self.assertEqual(result['state'], 'completed')
        self.assertEqual(len(self.client.calls), 6)
        self.assertEqual(self.client.calls[1]['context']['approved_draft']['positive'], positive)
        for stage in ('review1', 'review2', 'translate'):
            request = next(c for c in self.client.calls if c['stage'] == stage)
            self.assertEqual(request['context']['source_pair']['positive'], positive)
        final_review = self.client.calls[-1]['context']
        self.assertEqual(final_review['source_pair']['positive'], positive)
        self.assertEqual(final_review['english_pair']['positive'], english)
        exported = self.service.export(result['id']).decode('utf-8')
        self.assertIn('Positive prompt:\n' + english, exported)
        self.assertIn('Negative prompt:\nNo additional subjects.', exported)


if __name__ == '__main__':
    unittest.main()
