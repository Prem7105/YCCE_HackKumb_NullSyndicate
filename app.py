import asyncio as aio, json, os, re, httpx, websockets
from fastapi import FastAPI, WebSocket
from fastapi.staticfiles import StaticFiles
from urllib.parse import urlparse
app = FastAPI()
STT = 'wss://api.sarvam.ai/speech-to-text-realtime/ws?model=saaras:v4&language_code=auto&mode=codemix&stream_type=fast&endpointing=manual&encoding=linear16&sample_rate=16000'
from tutor import tutor

@app.websocket('/voice')
async def session(ui: WebSocket):
    origin=urlparse(ui.headers.get('origin',''))
    if origin.hostname not in ('localhost','127.0.0.1') or origin.netloc!=ui.headers.get('host'):
        return await ui.close()
    await ui.accept()
    key=os.getenv('SARVAM_API_KEY')
    if not key:
        await ui.send_json(dict(kind='error',text='Set SARVAM_API_KEY and restart'))
        return await ui.close()
    headers={'Api-Subscription-Key':key}
    turn=0
    history=[]
    waiting=aio.Queue()
    reply=None
    preference='auto'
    async def run(t,lang):
        try: await tutor(ui,headers,http,t,lang,history)
        except Exception as e:
            await ui.send_json(dict(kind='error',text='Tutor or TTS failed '+type(e).__name__,turn=t))
    async def uplink():
        nonlocal turn,reply,preference
        while True:
            m=await ui.receive()
            if m['type']=='websocket.disconnect': return
            if m.get('bytes'):
                await stt.send(m['bytes'])
                continue
            d=json.loads(m['text'])
            if d['event']=='speech_start':
                turn=d['turn']
                if reply: reply.cancel()
                await stt.send('{"event":"speech_start"}')
            elif d['event']=='speech_end':
                waiting.put_nowait(turn)
                await stt.send('{"event":"speech_end"}')
            elif d['event']=='terms':
                terms=list(dict.fromkeys(s.strip() for s in d['terms'] if s.strip()))
                if len(terms)>50 or any(len(s)>64 for s in terms):
                    await ui.send_json(dict(kind='error',text='Max 50 terms, 64 characters each'))
                else: await stt.send(json.dumps(dict(event='config.update',keyterms=terms)))
            elif d['event']=='language': preference=d['value']
    async def downlink():
        nonlocal reply
        async for msg in stt:
            d=json.loads(msg)
            event=d['event']
            if event=='session.begin': await ui.send_json(dict(kind='ready'))
            if event=='config.updated': await ui.send_json(dict(kind='ack'))
            if event=='error':
                await ui.send_json(dict(kind='error',text=str(d.get('code'))))
                if d.get('is_fatal'): return
            if event.startswith('transcript.'):
                t=turn
                if event=='transcript.final':
                    if waiting.empty(): continue
                    t=waiting.get_nowait()
                    if t!=turn: continue
                lang=preference if preference!='auto' else d.get('language')
                lang='mr-IN' if str(lang).startswith('mr') else 'hi-IN'
                await ui.send_json(dict(kind=event,turn=t,text=d['text'],lang=lang,detected=d.get('language')))
                if event=='transcript.final' and d['text'].strip():
                    history.append(dict(role='user',content=d['text']))
                    reply=aio.create_task(run(t,lang))
    try:
        async with httpx.AsyncClient() as http, websockets.connect(STT,additional_headers=headers) as stt:
            jobs=[aio.create_task(f()) for f in (uplink,downlink)]
            try:
                done,_=await aio.wait(jobs,return_when=aio.FIRST_COMPLETED)
                for job in done: job.result()
            finally:
                if reply: jobs.append(reply)
                for job in jobs: job.cancel()
                await aio.gather(*jobs,return_exceptions=True)
    except Exception as e:
        try: await ui.send_json(dict(kind='error',text='Session failed '+type(e).__name__))
        except Exception: pass
    finally:
        try: await ui.close()
        except Exception: pass
app.mount('/',StaticFiles(directory='static',html=True))
