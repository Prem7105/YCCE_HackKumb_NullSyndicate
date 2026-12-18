import asyncio as aio, json, os, re, httpx, websockets
TTS = 'wss://api.sarvam.ai/text-to-speech/ws?model=bulbul:v4-flash&send_completion_event=true'

async def tutor(ui, headers, http, turn, lang, history):
    system = f"""Teach STEM in natural {lang} in Devanagari with English technical terms.
Answer the latest question or correction directly. Start with one useful short sentence.
Use at most two sentences, under 36 words total. Speak numbers and operators naturally.
No greeting, filler, list, markdown or reasoning trace. Clarify missing information.
Then on a separate line output | followed by ONE relevant formula, code line or concept
in plain text. Never speak that line."""
    payload = dict(model=os.getenv('CHAT_MODEL','sarvam-105b-conversations'),stream=True,
                   messages=[dict(role='system',content=system)]+history[-6:])
    async with aio.timeout(25), websockets.connect(TTS, additional_headers=headers) as voice:
        config=dict(language_code=lang,speaker=os.getenv('TTS_SPEAKER','simran_en_customer'),
                    output_audio_codec='linear16',speech_sample_rate=16000, min_buffer_size=50)
        await voice.send(json.dumps(dict(type='config',data=config)))
        async def phrase(sentence):
            sentence=re.sub(r'[*#`_]+','',sentence).strip()
            if not sentence: return
            await voice.send(json.dumps(dict(type='text',data=dict(text=sentence))))
            await voice.send('{"type":"flush"}')
            while True:
                e=json.loads(await voice.recv())
                if e['type']=='audio':
                    await ui.send_json(dict(kind='pcm',turn=turn,audio=e['data']['audio']))
                elif e['type']=='event' and e['data']['event_type']=='final': return
                elif e['type']=='error': raise RuntimeError('TTS')
        text=buf=''
        async with aio.TaskGroup() as tasks:
            queue=aio.Queue()
            async def speak():
                while (p:=await queue.get()) is not None: await phrase(p)
            tasks.create_task(speak())
            async with http.stream('POST','https://api.sarvam.ai/v2/chat/completions',
                                   headers=headers,json=payload) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    if not line.startswith('data:'): continue
                    data=line[5:].strip()
                    if data=='[DONE]': break
                    choices=json.loads(data).get('choices')
                    if not choices: continue
                    token=choices[0]['delta'].get('content') or ''
                    if '|' not in text:
                        buf+=token.partition('|')[0]
                        if '|' in token or re.search(r'[।!?\n]|\.(?:\s|$)',buf):
                            await queue.put(buf)
                            buf=''
                    text+=token
            if buf: await queue.put(buf)
            await queue.put(None)
            spoken,_,card=text.partition('|')
            if card.strip(): await ui.send_json(dict(kind='card',turn=turn,text=card.strip()[:180]))
        history.append(dict(role='assistant',content=spoken.strip()))

