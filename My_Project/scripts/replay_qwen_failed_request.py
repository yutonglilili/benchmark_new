"""Replay a saved Agent's next native model request; never execute returned tools."""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import sys
import time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from openai import OpenAI
from robolab.benchmark.openai_workspace_agent import SYSTEM_INSTRUCTIONS, WORKSPACE_TOOLS


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--endpoint',default='http://127.0.0.1:8000/v1')
    p.add_argument('--model',default='Qwen3.8-27B-FP8-gpu3')
    a=p.parse_args();raw=a.source.read_bytes();history=json.loads(raw)['session_history']
    started=time.monotonic()
    report={'scope':'Native model-request replay only; returned tools are NOT executed',
            'source':str(a.source),'source_sha256':hashlib.sha256(raw).hexdigest()}
    try:
        client=OpenAI(api_key='local',base_url=a.endpoint,max_retries=0)
        response=client.responses.create(model=a.model,instructions=SYSTEM_INSTRUCTIONS,
            input=history,tools=WORKSPACE_TOOLS,parallel_tool_calls=False,
            reasoning={'effort':'medium'},max_output_tokens=20480,store=False,timeout=200,
            extra_body={'chat_template_kwargs':{'enable_thinking':True}})
        schemas={t['name']:t['parameters'] for t in WORKSPACE_TOOLS}
        errors=[];calls=[]
        for item in response.output:
            if item.type!='function_call':continue
            arguments=json.loads(item.arguments)
            if item.name not in schemas:errors.append(f'Unknown tool {item.name}')
            elif not isinstance(arguments,dict) or any(k not in arguments for k in schemas[item.name].get('required',[])):
                errors.append(f'Missing arguments for {item.name}')
            if item.name=='write_file' and str(arguments.get('path','')).endswith('.py'):
                try:ast.parse(arguments['content'])
                except SyntaxError as exc:errors.append(str(exc))
            calls.append({'name':item.name,'call_id':item.call_id,'argument_keys':list(arguments)})
        report.update(ok=response.status=='completed' and not errors and bool(calls or response.output_text.strip()),
            errors=errors,calls=calls,response=response.model_dump(exclude_none=True))
    except Exception as exc:report.update(ok=False,error=f'{type(exc).__name__}: {exc}')
    report['seconds']=time.monotonic()-started
    a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(report,indent=2))
    print(json.dumps({k:v for k,v in report.items() if k!='response'}),flush=True)
    return 0 if report['ok'] else 1


if __name__=='__main__':raise SystemExit(main())
