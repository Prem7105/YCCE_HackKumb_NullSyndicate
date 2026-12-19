"""Offline browser checks. Pass a patched disposable checkout as --integrated."""
import argparse
import json
import math
import os
import tempfile
import shutil
from pathlib import Path
from playwright.sync_api import sync_playwright

parser = argparse.ArgumentParser()
parser.add_argument("--integrated", type=Path)
parser.add_argument("--output", type=Path, default=Path("../aaroh-diagram-check"))
args = parser.parse_args()
args.output.mkdir(exist_ok=True, parents=True)
chrome = (os.getenv("CHROME_BIN") or shutil.which("google-chrome") or shutil.which("chromium")
          or str(Path(os.environ.get("ProgramFiles", "")) / "Google/Chrome/Application/chrome.exe"))
url = "http://127.0.0.1:18764/tests/frontend/lesson-diagrams/"
errors = []

# Instrument the native observer to detect leaks after replacement.
instrument = """window.watching = new Set()
window.ResizeObserver = class extends ResizeObserver {
  observe(el) { watching.add(this); super.observe(el) }
  disconnect() { watching.delete(this); super.disconnect() }
}"""

geometry = """() => {
  const fail = why => { throw Error(why+' sample '+select.value+' at '+innerWidth) }
  if (document.documentElement.scrollWidth > innerWidth) fail('page overflow')
  if (Number(select.value) === 11) {
    if (card.querySelector('aaroh-diagram')) fail('unexpected diagram')
    return
  }
  if (!card.querySelector('.ld-line[d]') || watching.size !== 1) fail('missing or leaked diagram')
  const all = [...card.querySelectorAll('.ld-node,.ld-tag:not([hidden])')]
  const plane = card.querySelector('.ld-plane').getBoundingClientRect()
  const rects = all.map(n=>n.getBoundingClientRect())
  all.forEach((n,i) => {
    const r = rects[i]
    if (n.scrollWidth > n.clientWidth+1 || n.scrollHeight > n.clientHeight+1) fail('clipped text '+n.textContent)
    if (r.left < plane.left || r.right > plane.right || r.top < plane.top || r.bottom > plane.bottom) fail('bounds')
    for (const t of rects.slice(i+1)) {
      if (r.left < t.right && r.right > t.left && r.top < t.bottom && r.bottom > t.top) fail('overlap')
    }
  })
  for (const line of card.querySelectorAll('.ld-line')) {
    const len = line.getTotalLength(), matrix = line.getScreenCTM()
    for (let s=1; s<len; s+=3) {
      const pt = line.getPointAtLength(s).matrixTransform(matrix)
      if (rects.some((r,i)=>all[i].classList.contains('ld-node') &&
        pt.x>r.left+1 && pt.x<r.right-1 && pt.y>r.top+1 && pt.y<r.bottom-1)) fail('edge intersects node')
    }
  }
}"""


def run(page, widths):
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.add_init_script(instrument)
    page.goto(url)
    for width in widths:
        if width:
            page.set_viewport_size({"width": width, "height": 880})
        for index in range(12):
            page.select_option("#examples", str(index))
            page.evaluate(geometry)
            if width in [1366, 390] and index in (0, 2, 3):
                page.screenshot(path=args.output/f"{width}-{index}.png", full_page=True)
    print(f"{len(widths)*12} layout checks passed")
    page.select_option("#examples", "0")
    nodes = page.locator(".ld-node")
    nodes.first.click()
    assert page.locator(".ld-line.ld-on").count() == 1
    assert page.locator(".ld-node.ld-soft").count() == 2
    page.keyboard.press("ArrowRight")
    page.keyboard.press("Enter")
    assert page.locator(".ld-line.ld-on").count() == 3
    assert "In" in page.inner_text(".ld-focus") and "Out" in page.inner_text(".ld-focus")
    page.keyboard.press("Escape")
    assert not page.locator(".ld-on").count()
    page.click(".ld-fit")
    page.click(".ld-reset")
    page.click("[aria-label='Zoom in']")
    assert page.inner_text(".ld-scale") == "115%"
    page.click("#cut")
    assert page.inner_text("#status") == "Paused" and nodes.count() == 4
    page.click("#reset")
    assert page.evaluate("watching.size") == 0
    page.select_option("#examples", "3")
    nodes.nth(1).click()
    page.click(".ld-fold")
    assert page.locator(".ld-node:visible").count() == 6
    page.click(".ld-fold")
    assert page.locator(".ld-node:visible").count() == 8
    page.click("#editor summary")
    page.click("#render")
    assert nodes.count() == 0
    page.click("#start")
    assert nodes.count() == 8
    page.click("#invalid")
    assert nodes.count() == 0 and "@" not in page.inner_text("#lesson")
    page.uncheck("#visual")
    page.select_option("#examples", "0")
    assert nodes.count() == 0
    page.check("#visual")
    page.click("#editor summary")
    page.click("#start")
    print("interaction checks passed")


benchmark = """() => {
  const large = '@graph[Network;A>send:B>read:C>load:D>pass:E>save:F>share:G>open:H>exit:A;A>link:E;B>check:G]'
  const measure = text => {
    const parse = [], render = []
    for (let i=0; i<120; i++) {
      const t = performance.now()
      for (let n=0; n<100; n++) LessonDiagrams.parse(text)
      const elapsed = (performance.now()-t)/100
      const g = LessonDiagrams.parse(text), start = performance.now()
      card.replaceChildren(LessonDiagrams.render(g))
      card.lastChild.getBoundingClientRect()
      if (i>=20) { parse.push(elapsed); render.push(performance.now()-start) }
      if (watching.size !== 1) throw Error('observer leak')
    }
    const stats = a => {
      a.sort((x,y)=>x-y)
      return {p50:+a[49].toFixed(4),p95:+a[94].toFixed(4)}
    }
    return {parseMs:stats(parse),renderMs:stats(render)}
  }
  const result = [measure(samples[0][2]),measure(large)]
  card.replaceChildren()
  if (watching.size) throw Error('observer leak')
  return result
}"""


def integrated(page):
    page.goto((args.integrated.resolve() / "static/index.html").as_uri())
    page.evaluate("""() => {
      const ok = (v,msg) => {if(!v) throw Error(msg)}
      const has = selector => el('card').querySelector(selector)
      const msg = {kind:'card',text:'@graph[Cycle;A>B>C>A]',session:'demo',turn:1,clause:1}
      const queue = patch => Visuals.queueScene({...msg,...patch})
      // Exercise the production dispatcher with synthetic receipts and an inert audio port.
      const s = {id:'demo',turn:1,terms:[],ready:true,strict:true,ctx:{},outputGate:{gain:{}},
        node:{port:{postMessage(){}}},texts:new Map(),clauses:new Map(),reported:new Set()}
      HUD.reset(s.id,false)
      Notes.reset(false)
      Visuals.reset('demo',1)
      receive(s,msg)
      ok(!has('aaroh-diagram'),'early dispatch')
      const receipt = {session:s.id,turn:1,clause:1,frame:128,offset:0}
      worklet(s,{...receipt,kind:'playback.start',text:'Water evaporates.'})
      ok(has('.ld-graph') && !el('log').textContent.includes('@graph'), 'transcript')
      receive(s,{...receipt,kind:'playback.cut',reason:'provider_failure'})
      receive(s,{...msg,text:'@map[T;A>B>C]'})
      ok(has('.ld-graph') && !el('paused').hidden, 'provider failure')
      worklet(s,{...receipt,kind:'speech_start',turn:2})
      receive(s,msg)
      ok(has('.ld-graph') && !el('paused').hidden, 'speech start')
      worklet(s,{...receipt,kind:'playback.start',turn:2})
      receive(s,{...msg,turn:2,text:'@map[T;A>B>C]'})
      worklet(s,{...receipt,kind:'playback.complete',turn:2})
      receive(s,{...msg,turn:2})
      ok(has('.ld-map') && el('paused').hidden, 'late dispatch')
      Visuals.reset('demo',1)
      ok(!queue({session:'stale'}) && !queue({turn:0}), 'stale')
      ok(queue() && !queue() && !has('aaroh-diagram'), 'early')
      Visuals.onPlaybackStart(msg,performance.now())
      ok(has('aaroh-diagram') && !queue(), 'start')
      ok(!Visuals.complete(msg).includes('@') && !queue(), 'late')
      const second = {...msg,clause:2}
      Visuals.onPlaybackStart(second,performance.now())
      ok(!queue({...second,text:'@map[bad;A>B>A]'}) && has('aaroh-diagram'), 'invalid')
      ok(queue({...second,text:'@map[Tree;A>B;A>C]'}) && has('.ld-map'), 'during')
      Visuals.onPlaybackCut(second)
      ok(!el('paused').hidden && !queue({clause:3}) && has('.ld-map'), 'cut')
      Visuals.reset('demo',2,true)
      ok(!queue() && has('.ld-map'), 'new turn')
      Visuals.reset('fresh',1)
      ok(!has('aaroh-diagram') && !queue(), 'reconnect')
      Visuals.reset('demo',1)
      el('visual').checked=false
      ok(!queue(),'disabled')
      el('visual').checked=true
      for (const [scene,selector] of [
        [{type:'array',values:[1,3,5],target:3,low:0,high:2,snippet:'binary_search'},'.array .mid'],
        [{type:'formula',expression:'F = ma'},'.formula'],
        [{type:'code',lines:['return 1']},'.code'],
        [{type:'matrix',matrix:[[1,2],[3,4]]},'.matrix-grid']
      ]) {
        Visuals.reset('demo',1)
        queue()
        queue({kind:'visual',scene})
        Visuals.onPlaybackStart(msg,performance.now())
        ok(has(selector) && !has('aaroh-diagram'),selector)
      }
      Visuals.reset('demo',1)
      queue({text:'F = ma'})
      Visuals.onPlaybackStart(msg,performance.now())
      ok(has('.formula'), 'ordinary card')
      Visuals.reset('demo',1)
      queue()
      Visuals.onPlaybackStart(msg,performance.now())
    }""")
    page.click("#lessonExpand")
    page.wait_for_selector("#lessonExpand[aria-pressed=true]", timeout=4000)
    assert page.locator("#lesson aaroh-diagram").is_visible()
    print("patched Visuals lifecycle, specialized scenes and full view passed")


with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=chrome)
    print(browser.version, flush=True)
    page = browser.new_page(reduced_motion="reduce")
    run(page, [320, 375, 390, 768, 1024, 1920, 1366])
    print(json.dumps(page.evaluate(benchmark)), flush=True)
    if args.integrated:
        integrated(page)
    browser.close()
    # Real Chrome default page zoom, isolated profile. Verify the resulting DPR.
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        profile = Path(tmp)/"Default"
        profile.mkdir()
        (profile/"Preferences").write_text(json.dumps({
            "partition": {"default_zoom_level": {"x": math.log(2, 1.2)}}
        }))
        ctx = p.chromium.launch_persistent_context(tmp, executable_path=chrome, no_viewport=True,
                                                  args=["--window-size=1366,880","--force-device-scale-factor=1"])
        zoomed = ctx.new_page()
        zoomed.goto(url)
        print("zoom viewport", zoomed.evaluate("[innerWidth,devicePixelRatio]"))
        assert zoomed.evaluate("devicePixelRatio") == 2
        run(zoomed, [None])
        ctx.close()
assert not errors, errors
