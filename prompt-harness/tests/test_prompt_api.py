import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import urllib.error
from src.prompt_api import ResponsesClient,APIError,settings
from src.prompt_agents import schema
from src.prompt_grounding import review_plan

class Opener:
    def __init__(self,data):self.data=data;self.requests=[]
    def open(self,request,timeout):
        self.requests.append(request)
        if isinstance(self.data,Exception):raise self.data
        return io.BytesIO(json.dumps(self.data).encode())

class APIContractTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)
        (self.root/'.env').write_text('OPENAI_API_KEY=synthetic-secret\nOPENAI_TEXT_MODEL=synthetic-model\n')
        self.env=patch.dict('os.environ',{},clear=True);self.env.start();self.addCleanup(self.env.stop)
    def request(self,client):
        return {'identity':client.identity(),'instructions':'role','context':{'original':'source'},'stage':'enhance','schema':schema('enhance','a'*64,'image',[])}
    def test_key_server_only_fixed_endpoint_store_false_and_no_tools(self):
        opener=Opener({'status':'completed','id':'synthetic-response','model':'synthetic-model','usage':{'total_tokens':2,'private':'ignore'},'output':[{'type':'message','content':[{'type':'output_text','text':'{"ok":true}'}]}]})
        client=ResponsesClient(self.root,opener);req=self.request(client);value,receipt=client.execute(req)
        self.assertEqual(value,{'ok':True});sent=opener.requests[0];body=json.loads(sent.data)
        self.assertEqual(sent.full_url,'https://api.openai.com/v1/responses');self.assertFalse(body['store']);self.assertEqual(body['tools'],[])
        self.assertNotIn('synthetic-secret',json.dumps(req));self.assertNotIn('synthetic-secret',json.dumps(receipt));self.assertNotIn('private',receipt['usage'])
        self.assertEqual(len(opener.requests),1)
    def test_quota_detail_sanitized_and_never_retried(self):
        error=urllib.error.HTTPError('https://api.openai.com',429,'private error',{},io.BytesIO(b'{"error":{"code":"insufficient_quota","message":"synthetic-secret"}}'))
        opener=Opener(error);client=ResponsesClient(self.root,opener)
        with self.assertRaises(APIError) as raised:client.execute(self.request(client))
        self.assertEqual(raised.exception.code,'insufficient_quota');self.assertNotIn('synthetic-secret',str(raised.exception));self.assertEqual(len(opener.requests),1)
    def test_config_change_prevents_send(self):
        opener=Opener({});client=ResponsesClient(self.root,opener);req=self.request(client)
        (self.root/'.env').write_text('OPENAI_API_KEY=other-secret\nOPENAI_TEXT_MODEL=synthetic-model\n')
        with self.assertRaises(APIError):client.execute(req)
        self.assertEqual(len(opener.requests),0)
    def test_direct_network_permission_failure_is_sanitized_unknown_and_not_retried(self):
        opener=Opener(PermissionError(13,'synthetic-secret'))
        client=ResponsesClient(self.root,opener)
        with self.assertRaises(APIError) as raised:client.execute(self.request(client))
        self.assertEqual(raised.exception.code,'network_access_denied')
        self.assertTrue(raised.exception.unknown)
        self.assertNotIn('synthetic-secret',str(raised.exception))
        self.assertEqual(len(opener.requests),1)
    def test_url_wrapped_network_permission_failure_keeps_no_replay_semantics(self):
        opener=Opener(urllib.error.URLError(PermissionError(13,'synthetic-secret')))
        client=ResponsesClient(self.root,opener)
        with self.assertRaises(APIError) as raised:client.execute(self.request(client))
        self.assertEqual(raised.exception.code,'network_access_denied')
        self.assertTrue(raised.exception.unknown)
        self.assertNotIn('synthetic-secret',str(raised.exception))
        self.assertEqual(len(opener.requests),1)
    def test_other_transport_failures_still_remain_unknown_without_retries(self):
        opener=Opener(urllib.error.URLError('synthetic-private-detail'))
        client=ResponsesClient(self.root,opener)
        with self.assertRaises(APIError) as raised:client.execute(self.request(client))
        self.assertEqual(raised.exception.code,'outcome_unknown')
        self.assertTrue(raised.exception.unknown)
        self.assertNotIn('synthetic-private-detail',str(raised.exception))
        self.assertEqual(len(opener.requests),1)
    def test_review_wire_schema_has_bounded_ids_and_no_generated_quote_fields(self):
        context={'purpose':'image','review_items':[{'id':'R1','polarity':'positive','source_quote':'대상 하나','target_quote':'대상 하나'}]}
        ids=['R1','purpose'];context['review_checks']=review_plan(ids,context['review_items'])
        opener=Opener({'status':'completed','output':[{'type':'message','content':[{'type':'output_text','text':'{"wire_probe":true}'}]}]})
        client=ResponsesClient(self.root,opener)
        req={'identity':client.identity(),'instructions':'review role','context':context,'stage':'review1','schema':schema('review1','a'*64,'image',ids,context['review_checks'])}
        value,_=client.execute(req);self.assertEqual(value,{'wire_probe':True})
        body=json.loads(opener.requests[0].data);wire=body['text']['format']
        self.assertTrue(wire['strict']);self.assertEqual(wire['schema']['type'],'object')
        for branch in wire['schema']['properties']['checks']['items']['anyOf']:
            self.assertEqual(branch['properties']['citation_ids']['items']['enum'],['R1'])
            self.assertNotIn('source_quote',branch['properties']);self.assertFalse(branch['additionalProperties'])
        self.assertEqual(json.loads(body['input'][0]['content'])['review_checks'],context['review_checks'])
    def test_identity_is_stable_across_server_client_restart(self):
        first=ResponsesClient(self.root,Opener({}));second=ResponsesClient(self.root,Opener({}))
        self.assertEqual(first.identity(),second.identity())
        self.assertNotIn('synthetic-secret',json.dumps(first.identity()))
    def test_binding_and_send_use_the_same_configuration_snapshot(self):
        opener=Opener({});client=ResponsesClient(self.root,opener);request=self.request(client)
        with patch('src.prompt_api.settings',side_effect=[('other-synthetic-key','synthetic-model'),('synthetic-secret','synthetic-model')]) as read:
            with self.assertRaises(APIError):client.execute(request)
        self.assertEqual(read.call_count,1)
        self.assertEqual(opener.requests,[])

if __name__=='__main__':unittest.main()
