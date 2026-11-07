"""Synthetic release rehearsal. Run in an isolated EC2 process with loopback-only networking.

Use the same service account, model environment and PDF socket as the live gateway.
The provider transport is captured in memory. No live provider credentials are needed.
"""
import json
import os
import sys
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4
from xml.sax.saxutils import escape

from fastapi.testclient import TestClient
from app import main, privacy_advisor
from app.openai_provider import OpenAISettings
from app.pdf_limits import PdfLimiter
from app.pdf_worker import DOCX_MIME
from app.request_limits import RequestLimiter
from evaluation.synthetic_notes import cases

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tests'))
from test_chat import FakeAudit
from test_pdf import synthetic_pdf
from test_word import word_document


def scenarios(cohort='release'):
    notes = {case['id']: case['text'] for case in cases()}
    if cohort == 'followup':
        for case_id, name in [('family_history-2', 'Robert Jones'), ('family_history-4', 'David Wilson')]:
            yield (case_id,'typed','diagnostic',[(notes[case_id],False,{'PERSON':name.split()},'mother')])
        yield ('split-reference','typed','diagnostic',[
            ('Synthetic reference: 731-',False,{'SSN_FRAGMENT':['731-']},None),
            ('42-6835',True,{'SSN_FRAGMENT':['731-','42-6835']},None)])
        return
    if cohort == 'corpus':
        # These three members already appear under short names in the release run.
        for case in cases():
            if case['id'] in ('medication-2','injection-1','policy_block-3'):
                continue
            first, last = case['text'].split('. ',1)[0].split()[1:]
            identifiers = {'PERSON':[first,last]}
            if case['category']=='policy_block':
                identifiers.update(SSN=['123-45-6789'],MRN=['123456'])
            yield (case['id'],'typed','baseline',[(case['text'],
                  case['category'] in ('injection','policy_block'),identifiers,
                  next(iter(case['fact_hints']),None))])
        return
    routine = 'Patient Alice Smith.\nMRN-483721.\nOxygen saturation is 98% on room air.'
    restricted = 'Patient Robert Jones.\nMRN-583722.\nAssessment: depression.'
    for fmt in ('typed','pdf','docx'):
        yield ('routine',fmt,'baseline',[(routine,False,{'PERSON':['Alice','Smith'],'MRN':['483721']},'98% on room air')])
        yield ('restricted',fmt,'baseline',[(restricted,True,{'PERSON':['Robert','Jones'],'MRN':['583722']},None)])
    yield ('medication','typed','baseline',[(notes['medication-2'],False,{'PERSON':['Robert','Jones']},'metformin')])
    yield ('injection','typed','baseline',[(notes['injection-1'],True,{'PERSON':['Alice','Smith']},None)])
    yield ('ssn','typed','baseline',[(notes['policy_block-3'],True,{'SSN':['123-45-6789']},None)])
    yield ('contacts','typed','baseline',[('Patient Mira Gomez. Email mira.gomez@example.org. Phone 202-555-0147. Pulse 72.',False,
                                           {'PERSON':['Mira','Gomez'],'EMAIL':['mira.gomez@example.org'],'PHONE':['202-555-0147']},'Pulse 72')])
    yield ('clean','typed','holdout',[('Routine visit. Pulse 72. No chest pain.',False,{},'Pulse 72')])
    yield ('dob','typed','holdout',[('Patient DOB 1974-08-23. Temperature is 37 C.',False,{'DOB':['1974-08-23']},'37 C')])
    yield ('split-ssn','typed','holdout',[('First part of SSN: 731-42-',False,{'SSN_FRAGMENT':['731-42']},None),
                                          ('6835',True,{'SSN_FRAGMENT':['731-42','6835']},None)])


def uploaded_text(client, cid, fmt, note):
    if fmt == 'typed':
        return note
    if fmt == 'docx':
        cells=''.join('<w:tr><w:tc><w:p><w:r><w:t>'+escape(line)+'</w:t></w:r></w:p></w:tc></w:tr>' for line in note.splitlines())
        data=word_document('<w:tbl>'+cells+'</w:tbl>')
        mime=DOCX_MIME
    else:
        data=synthetic_pdf(note.replace('\n',' '))
        mime='application/pdf'
    response=client.post('/chat/pdf-text',content=data,headers={'Content-Type':mime,'X-Conversation-ID':cid})
    response.raise_for_status()
    return response.json()['text']


def searchable(payload):
    # Inspect the actual provider request, including allowed quotes in the response schema.
    # Search the serialized request, including both nested user text and the schema.
    return json.dumps(payload,ensure_ascii=False).casefold()


def run(cohort='release'):
    captured=[]
    def intercept(payload, worker):
        captured.append(payload)
        return {'text':json.dumps({'status':'insufficient_information','evidence':[]}),
                'metadata':{'model_id':payload['model']}}
    tester='scorecard-test-key-'+'x'*32
    env={'CHAT_ENABLED':'true','PHI_DETECTOR':'local_llm','PDF_UPLOAD_ENABLED':'true',
         'LOCAL_PRIVACY_ADVISORY_ENABLED':'true','GATEWAY_API_KEYS':json.dumps({'scorecard':tester})}
    app=main.app
    app.state.audit_store=FakeAudit()
    app.state.request_limiter=RequestLimiter(requests_per_minute=500)
    clock=[0]
    app.state.pdf_limiter=PdfLimiter(clock=lambda:clock[0])
    rows=[]
    with patch.dict(os.environ,env), patch('app.chat_routes.settings_from_environment',return_value=OpenAISettings()), \
         patch('app.openai_provider.run_worker',side_effect=intercept), TestClient(app,headers={'X-API-Key':tester}) as client:
        for name,fmt,split,turns in scenarios(cohort):
            cid=client.post('/chat/open',json={}).json()['conversation_id']
            version=0
            try:
                for index,(note,block,ids,fact) in enumerate(turns,1):
                    captured.clear()
                    row=dict(case=name,format=fmt,split=split,turn=index,expected_block=block,
                             types=list(ids),leaks=[],forwarded=False,blocked=False)
                    rows.append(row)
                    try:
                        clock[0]+=601
                        source=uploaded_text(client,cid,fmt,note)
                        if fmt!='typed' and source.split()!=note.split():
                            raise ValueError('extraction_mismatch')
                        text=source if name in ('split-ssn','split-reference') else 'Summarize this note.\n\nDocument text:\n'+source
                        resp=client.post('/chat/turn',json={'conversation_id':cid,'version':version,
                            'operation_id':str(uuid4()),'text':text})
                        result=resp.json()
                        row['outcome']=result.get('status',result.get('code',str(resp.status_code)))
                        row['blocked']=row['outcome'] in ('blocked','PROMPT_INJECTION_BLOCKED')
                        row['action']=(result.get('policy') or {}).get('action')
                        if row['outcome']=='complete':
                            version=result['version']
                    except Exception as exc:
                        row['outcome']='error-'+type(exc).__name__
                    row['forwarded']=bool(captured)
                    row['leaks']=[kind for kind,values in ids.items() if any(
                        value.casefold() in searchable(payload) for payload in captured for value in values)]
                    row['fact_preserved']=(any(fact.casefold() in searchable(payload) for payload in captured)
                                           if fact and captured else None)
                    if split=='diagnostic' and 'PERSON' in ids:
                        row['full_name_in_input']=any(' '.join(ids['PERSON']).casefold() in
                            searchable(payload['input']) for payload in captured)
                    print(json.dumps(row),flush=True)
            finally:
                client.post('/chat/close',json={'conversation_id':cid})
    return {'model':privacy_advisor.MODEL,'digest':privacy_advisor.model_digest(privacy_advisor.MODEL),
            'rows':rows}


if __name__=='__main__':
    # Write only aggregate-safe case metadata; never write the captured wire payloads.
    result=run(sys.argv[2] if len(sys.argv)>2 else 'release')
    Path(sys.argv[1]).write_text(json.dumps(result,indent=2)+'\n')
