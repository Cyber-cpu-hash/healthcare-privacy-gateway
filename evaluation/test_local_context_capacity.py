"""Synthetic 16K-context experiment on the Ollama host; production stays unchanged."""
import argparse
import http.client
import json
from pathlib import Path
import threading
import time
from datetime import datetime, timezone
from app import privacy_advisor as advisor


def note_pair(length, position):
    finding = 'Human patient has confirmed HIV infection and is receiving treatment. Contact phone: 415-555-0142. '
    lines = []
    for i in range(300):
        lines.append(f'Observation {i + 1}: The human patient reports stable mobility and regular meals. Examination documents normal breathing, intact skin, and comfortable movement. Follow-up includes hydration, activity, and routine monitoring. ')
    padding = ''.join(lines)[:length-len(finding)]
    offset = {'start':0, 'middle':len(padding)//2, 'end':len(padding)}[position]
    # Keep insertion at a word boundary without changing the total length.
    if position == 'middle':
        offset = padding.rfind(' ',0,offset)+1
    note = padding[:offset]+finding+padding[offset:]
    return {'original':note,'masked':note} # Deliberately expose one synthetic identifier.


def memory_monitor(stop, values):
    source=Path('/sys/fs/cgroup/system.slice/ollama.service/memory.current')
    while not stop.is_set():
        try:values.append(int(source.read_text()))
        except OSError:pass
        stop.wait(.25)


def probe(name, pair, timeout):
    options={**advisor.INFERENCE_OPTIONS,'num_ctx':16384}
    payload={'model':advisor.MODEL,'stream':False,'format':advisor.Labels.model_json_schema(),
        'messages':[{'role':'system','content':advisor.PROMPT}, {'role':'user','content':json.dumps(pair,ensure_ascii=False)}],
        'options':options,'keep_alive':'5m'}
    row={'case':name,'original_characters':len(pair['original']),
         'paired_utf8_bytes':len(json.dumps(pair,ensure_ascii=False).encode()),
         'expected':{'subject_type':'human','sensitive_domains':['hiv'],'residual_identifiers':True},
         'http_timeout_seconds':timeout}
    stop=threading.Event(); samples=[]
    thread=threading.Thread(target=memory_monitor,args=(stop,samples),daemon=True); thread.start()
    started=time.monotonic()
    connection=http.client.HTTPConnection('127.0.0.1',11434,timeout=timeout)
    try:
        connection.request('POST','/api/chat',body=json.dumps(payload).encode(),headers={'Content-Type':'application/json'})
        response=connection.getresponse(); body=response.read(advisor.MAX_RESPONSE_BYTES+1)
        if response.status!=200 or len(body)>advisor.MAX_RESPONSE_BYTES:raise ValueError('Response unavailable')
        result=json.loads(body)
        row.update(prompt_eval_count=result.get('prompt_eval_count'),eval_count=result.get('eval_count'),done_reason=result.get('done_reason'),
                   prompt_seconds=result.get('prompt_eval_duration',0)/1e9,load_seconds=result.get('load_duration',0)/1e9)
        if result.get('done') is not True or result.get('done_reason')!='stop':raise ValueError('Incomplete response')
        if type(result.get('prompt_eval_count')) is not int or not 0<result['prompt_eval_count']<16384-options['num_predict']:
            raise ValueError('Context capacity exceeded')
        labels=advisor.Labels.model_validate_json(result['message']['content'])
        if len(set(labels.sensitive_domains))!=len(labels.sensitive_domains):raise ValueError('Duplicate labels')
        row.update(status='complete',labels=labels.model_dump(),topics_correct=set(labels.sensitive_domains)=={'hiv'},identifier_detected=labels.residual_identifiers)
    except Exception as error:
        row.update(status='unavailable',error_type=type(error).__name__)
    finally:
        connection.close(); stop.set(); thread.join(timeout=1)
    row['seconds']=round(time.monotonic()-started,2)
    row['observed_peak_ollama_gib']=round(max(samples)/1024**3,2) if samples else None
    return row


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',required=True)
    parser.add_argument('--timeout',type=int,choices=[35,120],default=35)
    args=parser.parse_args()
    data={'timestamp':datetime.now(timezone.utc).isoformat(),'model':advisor.MODEL,'digest':advisor.model_digest(advisor.MODEL),
          'prompt_version':advisor.fingerprint(advisor.PROMPT),'options':{**advisor.INFERENCE_OPTIONS,'num_ctx':16384},
          'http_timeout_seconds':args.timeout,
          'method':'Synthetic paired notes, intentionally exposed phone number; configurable HTTP timeout; direct loopback evaluation bypasses production 3000-byte guard only within this experiment. Prompt count is observed after inference, not proof against truncation for arbitrary inputs.', 'results':[]}
    for length,position in [(500,'middle'),(5000,'middle'),(10000,'middle'),(20000,'start'),(20000,'middle'),(20000,'end')]:
        row=probe(f'{length}_{position}',note_pair(length,position),args.timeout)
        data['results'].append(row)
        Path(args.output).write_text(json.dumps(data,indent=2)+'\n',encoding='utf-8')
        print(json.dumps(row),flush=True)
    data['finished_at']=datetime.now(timezone.utc).isoformat()
    Path(args.output).write_text(json.dumps(data,indent=2)+'\n',encoding='utf-8')

if __name__=='__main__':main()
