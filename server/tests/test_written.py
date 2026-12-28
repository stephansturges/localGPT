"""Verify request routing through the installed WebUI extension's provider contract."""
import copy
from pathlib import Path
import sys
from types import SimpleNamespace as NS
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'localgpt'))
import chat_effort as mode


def make(text='What is a rainbow?'):
    user = {'role':'user','content':text}
    return {'model':mode.MODEL,'stream':True,'max_tokens':4096,
            'metadata':dict(user_message=copy.deepcopy(user), session_id='session', chat_id='chat',
                            message_id='reply', features=dict(web_search=True,voice=False,
                                                          image_generation=True,memory=True)),
            'messages':[user], 'tools':[{'type':'function','function':{'name':'search_web'}}]}


class Written(unittest.TestCase):
    def setUp(self):
        self.req=NS(state=NS(),url=NS(path='/api/chat/completions'),cookies={})

    def check_route(self,body,effort=None,budget=None,label='balanced'):
        before=copy.deepcopy(body)
        self.assertEqual(mode.apply(self.req,body),label)
        if label:
            before.setdefault('stream_options',dict(include_usage=True))
        if effort:
            before['reasoning_effort']=effort
        if budget:
            before['thinking_token_budget']=budget
        self.assertEqual(body,before)

    def test_short_turns_do_not_change_tools_or_output_length(self):
        for text in ['Hello!', 'Please explain how a windmill works.', "What’s the capital of Italy?",
                     'Explique-moi les couleurs du ciel.', 'Quelle est la capitale de la Belgique ?',
                     'Translate this into French: My train is blue.', 'Rewrite this as a friendly invitation: Our picnic starts at noon in the park.',
                     'Tell me in six short sentences how a rainbow forms.',
                     'Explain why ice floats on water in one short sentence.']:
            with self.subTest(text=text):
                self.check_route(make(text),'low',96)

    def test_substantial_turns(self):
        for text in ['Explain how to solve this integral', 'How do I debug the script?', 'Who is the current president?',
                     'Quelle est la météo aujourd’hui ?', 'Explain TCP then contrast it with UDP',
                     'What is the square root of 32084?', 'What is a safe dose of paracetamol?', 'How do I treat chest pain?',
                     'What is the best design for my building?', 'Explain in depth why objects float',
                     'Hello, please do deep research with sources.', 'Translate https://example.com', 'Tell me about the earlier files.',
                     'Explain why this works with a proof', 'Explain this ' + 'very '*37 + 'carefully',
                     'What is a quark? How does it work?', 'Compare TCP and UDP for streaming.',
                     'Please investigate a bug in my code.', 'Write a plan', 'What is the latest version?', 'What is ' + 'a'*235]:
            with self.subTest(text=text):
                self.check_route(make(text))

    def test_user_choices(self):
        for choice,effort,cap in [('quick','low',256),('deep','high',None),('balanced','low',96)]:
            self.req.cookies[mode.COOKIE]=choice
            self.check_route(make(),effort,cap,choice)
        for settings in [dict(chat_template_kwargs=dict(enable_thinking=True)),dict(response_format={'type':'json_object'}),
                         dict(tool_choice='required')]:
            self.check_route(dict(make(),**settings))
        for settings in [dict(reasoning_effort='high'),dict(thinking_token_budget=12),
                         dict(reasoning_budget=0),dict(chat_template_kwargs=dict(enable_thinking=False))]:
            self.check_route(dict(make(),**settings),label='custom')

    def test_voice_and_noninteractive(self):
        for extras in [dict(features={'voice':True}),dict(params={'model_controls':{'x':1}}),
                       dict(files=['upload']),dict(automation_id='test'),dict(user_message=None),
                       dict(user_message=dict(role='user',content='What is a rainbow?',files=[{}]))]:
            body=make()
            body['metadata'].update(extras)
            self.check_route(body)
        for key,value in [('task','title_generation'),('session_id',None),('message_id','')]:
            body=make()
            body['metadata'][key]=value
            self.check_route(body,label=None)
        self.check_route(dict(make(),model='localgpt-deep-research'),label=None)
        self.req.state.internal=True
        self.check_route(make(),label=None)
        self.req.state.internal=False
        self.req.url.path='/v1/chat/completions'
        self.check_route(make(),label=None)

    def test_history_and_continuations(self):
        for item in [dict(role='assistant',tool_calls=[{}],content=''),dict(role='tool',content='evidence'),
                     dict(role='assistant',content='a'*3201),dict(role='assistant',content='text',reasoning_content='a'*3201),
                     dict(role='user',content=[{'type':'image_url'}])]:
            body=make()
            body['messages'].insert(0,item)
            self.check_route(body)
        body=make()
        body['messages'][0]['content']+=' with additional instructions'
        self.check_route(body)
        body=make()
        body['messages'].append(dict(role='tool',content='42'))
        self.check_route(body)
        body=make()
        body['messages'][:0]=[dict(role='user',content='hello'),dict(role='assistant',content='Welcome')]
        body['metadata']['features']['web_search']=False
        body['tools']=[]
        self.check_route(body,'low',96)


if __name__=='__main__':
    unittest.main()
