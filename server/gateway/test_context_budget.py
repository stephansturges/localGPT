import json
import unittest
import httpx
from context_budget import budgeted_post

ERROR={'error':{'message':"This model's maximum context length is 32768 tokens. However, you requested 8192 output tokens and your prompt contains at least 24577 input tokens",'param':'input_tokens'}}
class BudgetTests(unittest.IsolatedAsyncioTestCase):
    async def exercise(self, *, stream=False, status=400, error=ERROR, field='max_tokens', second_status=200):
        calls=[]
        body={'model':'qwen3.8-27b-coder390','messages':[{'role':'user','content':'synthetic'}],field:8192,'tools':[{'type':'function','function':{'name':'test','parameters':{'type':'object'}}}],'chat_template_kwargs':{'enable_thinking':True}}
        async def handler(req):
            sent=json.loads(req.content);calls.append((req.url.path,sent))
            self.assertEqual(req.url.path,'/v1/chat/completions')
            return httpx.Response(status if len(calls)==1 else second_status,json=error if len(calls)==1 or second_status==400 else {'choices':[]})
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            response=await budgeted_post(client,'http://backend.example/v1/chat/completions',body,{},stream=stream)
            await response.aread();await response.aclose()
        return calls,body,response.status_code
    async def test_stream_and_nonstream_preserve_context(self):
        for stream in (True,False):
            calls,original,status=await self.exercise(stream=stream)
            self.assertEqual(status,200);self.assertEqual(len(calls),2)
            expected=dict(original);expected.pop('max_tokens');self.assertEqual(calls[1][1],expected)
            self.assertEqual(original['max_tokens'],8192)
            self.assertEqual(calls[1][1]['tools'],original['tools'])
            self.assertEqual(calls[1][1]['chat_template_kwargs'],original['chat_template_kwargs'])
    async def test_input_only_overflow_stays_error(self):
        error={'error':{'message':'Input exceeds maximum context length','param':'input_tokens'}}
        calls,_,status=await self.exercise(error=error)
        self.assertEqual(len(calls),1);self.assertEqual(status,400)
    async def test_unrelated_errors_not_retried(self):
        for status,error in ((503,ERROR),(400,{'error':{'message':'Invalid tools','param':'tools'}})):
            calls,_,_=await self.exercise(status=status,error=error)
            self.assertEqual(len(calls),1)
    async def test_retry_is_bounded(self):
        calls,_,status=await self.exercise(second_status=400)
        self.assertEqual(len(calls),2);self.assertEqual(status,400)
    async def test_success_keeps_original_budget(self):
        calls,original,status=await self.exercise(status=200)
        self.assertEqual(len(calls),1);self.assertEqual(calls[0][1],original)
    async def test_completion_token_alias(self):
        calls,_,_=await self.exercise(field='max_completion_tokens')
        self.assertNotIn('max_completion_tokens',calls[-1][1]);self.assertNotIn('max_tokens',calls[-1][1])
if __name__=='__main__':unittest.main()
