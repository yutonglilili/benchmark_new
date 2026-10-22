"""Check the tokenizer request against vLLM chat-completion normalization."""
import json
from pathlib import Path
import shutil
import subprocess

import pytest


def test_tokenizer_normalizes_without_mutating_generation_payload():
    node = shutil.which('node')
    if node is None:
        pytest.skip('Node required')
    module = Path('robolab/benchmark/harness_transport.mjs').resolve().as_uri()
    script = r'''
import assert from 'node:assert/strict';
const { tokenizerPayload, tokenizeContext } = await import(MODULE);
const payload = {model:'qwen', messages:[
 {role:'assistant',content:'one',reasoning_content:'old'},
 {role:'assistant',content:'two',reasoning_content:'deprecated',reasoning:'current'},
 {role:'assistant',content:'three',reasoning_content:'fallback',reasoning:null},
 {role:'user',content:'next'}]};
const original = JSON.stringify(payload);
assert.equal(tokenizerPayload(payload,false),payload);
const normalized = tokenizerPayload(payload,true);
assert.equal(normalized.messages[0].reasoning,'old');
assert.equal(normalized.messages[1].reasoning,'current');
assert.equal(normalized.messages[2].reasoning,'fallback');
assert.equal('reasoning_content' in normalized.messages[0],false);
assert.equal(JSON.stringify(payload),original);
process.env.DSH_NORMALIZE_TOKENIZER_REASONING='1';
await tokenizeContext('http://localhost/v1/chat/completions',payload,{
 fetchImpl: async (url, options) => {
  const body=JSON.parse(options.body);
  assert.deepEqual(body.messages,normalized.messages);
  assert.equal(body.return_token_strs,false);
  return new Response(JSON.stringify({count:6503,max_model_len:131072}));
 }});
assert.equal(JSON.stringify(payload),original);
'''.replace('MODULE', json.dumps(module))
    subprocess.run([node, '--input-type=module', '-e', script], check=True,
                   capture_output=True, text=True)
