"""Local-only Responses token counter using the deployed vLLM conversion.

Run in the model server's vLLM environment. It performs no generation and
accepts only the four in-scope loopback model ports.
"""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import requests
from vllm.entrypoints.openai.responses.protocol import ResponsesRequest
from vllm.entrypoints.openai.responses.utils import construct_input_messages, construct_tool_dicts


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= 100_000_000:
                raise ValueError('Invalid request size')
            data = json.loads(self.rfile.read(length))
            port = int(data.pop('port', 8000))
            if port not in (8000, 8001, 8002, 8003):
                raise ValueError('Port outside research endpoints')
            request = ResponsesRequest.model_validate(data)
            messages = construct_input_messages(request_instructions=request.instructions,
                request_input=request.input, prev_msg=None, prev_response_output=None)
            # /tokenize validates Chat content parts, whereas Responses' native
            # converter intentionally leaves input_text/input_image unchanged.
            for message in messages:
                if isinstance(message.get('content'), list):
                    converted = []
                    for part in message['content']:
                        part = dict(part)
                        if part.get('type') in ('input_text', 'output_text'):
                            part = {'type':'text', 'text':part['text']}
                        elif part.get('type') == 'input_image':
                            image = {'url':part['image_url']}
                            if part.get('detail'): image['detail'] = part['detail']
                            part = {'type':'image_url', 'image_url':image}
                        converted.append(part)
                    message['content'] = converted
            tool_dicts = construct_tool_dicts(request.tools, request.tool_choice,
                exclude_tools_when_tool_choice_none=False)
            body = {'model':request.model, 'messages':messages,
                    'tools':tool_dicts, 'chat_template_kwargs':{
                        'enable_thinking':True,
                        'reasoning_effort':request.reasoning.effort if request.reasoning else 'medium'}}
            client = requests.Session(); client.trust_env = False
            response = client.post(f'http://127.0.0.1:{port}/tokenize',json=body,timeout=60)
            response.raise_for_status()
            payload = {'count':response.json()['count']}
            code = 200
        except Exception as exc:
            payload = {'error':f'{type(exc).__name__}: {exc}'}
            code = 400
        encoded=json.dumps(payload).encode()
        self.send_response(code);self.send_header('Content-Type','application/json')
        self.send_header('Content-Length',str(len(encoded)));self.end_headers()
        self.wfile.write(encoded)

    def log_message(self, *_args):
        pass  # Do not log prompt/history contents.


if __name__ == '__main__':
    server = ThreadingHTTPServer(('127.0.0.1', 8804), Handler)
    print('Responses token counter listening on loopback:8804', flush=True)
    server.serve_forever()
