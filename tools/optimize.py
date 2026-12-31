#!/usr/bin/env python3
"""index.html의 첫 화면을 빠르게 만드는 후처리.

편집기가 만든 index.html과 이미 처리된 index.html 어느 쪽에 실행해도 결과가 같다.
 - 글꼴: 첫 화면 글자는 HTML 안에 넣고, 사이트에 쓰인 글자(core)와 나머지 글자는 필요할 때만 WOFF2로 받는다.
 - 지도: MapLibre를 이 저장소에서 제공하고, 첫 화면이 그려진 뒤에 실행한다.
 - 목록: 프로젝트 목록을 HTML에 미리 넣어 스크립트를 기다리지 않는다.
 - 재방문: sw.js가 저장해 둔 화면을 바로 띄운다.

실행: pip install fonttools brotli && python3 tools/optimize.py
"""
import base64, hashlib, html, json, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INDEX = ROOT / 'index.html'
FONTS = ROOT / 'assets/fonts'
VENDOR = 'assets/vendor/maplibre-5.6.2/maplibre-gl'
# 지도 지명에 자주 나오는 글자. 한 파일에 모아 두면 지도가 뜰 때 받는 글꼴 수가 줄어든다.
PLACES = ('서울특별시부산대구인천광주전울세종경기도강원충청북남제라상군읍면동리로길역산천수안성남양용고화평택파김포시흥하광명의정왕오이여주가연'
          '춘원속초척릉태백삼횡영월창선철구인제진해옥보은괴음단당논계룡금부청예홍서태익완무장임실순담곡례흥강함신나목밀거통사령거창합'
          '마중종용은평악송관작등포노도봉초랑북성문대금곳량이촌잠실암석촌방학내외신구교현지법발죽황학곤당정호미새개운온아탄봉덕풍')


def once(text, old, new):
    if text.count(old) != 1:
        raise SystemExit(f'예상한 코드가 {text.count(old)}번 나옵니다. 최적화를 중단합니다: {old[:80]}')
    return text.replace(old, new)


def restore(t):
    """이전에 넣은 부분을 걷어내 처음 상태로 돌린다."""
    t = re.sub(r'/\*fast-font (\S+)\*/.*?/\*/fast-font\*/',
               lambda m: f'url("{m[1]}") format("truetype")', t, flags=re.S)
    t = re.sub(r'\n?<!--fast-->.*?<!--/fast-->', '', t, flags=re.S)
    t = re.sub(r'(<div id="map-list">).*?(</div>)', r'\1\2', t, count=1, flags=re.S)
    t = re.sub(r'(id="map-count">)\d*(</span>)', r'\1\2', t, count=1)
    return t


def ranges(cps):
    out, cps = [], sorted(cps)
    start = prev = cps[0]
    for c in cps[1:] + [None]:
        if c != (prev + 1):
            out.append(f'U+{start:X}' + (f'-{prev:X}' if prev != start else ''))
            start = c
        prev = c
    return ','.join(out)


def make_subset(src, cps, name, hashed=False):
    from fontTools import subset
    from fontTools.ttLib import TTFont
    opts = subset.Options(flavor='woff2', layout_features=['*'], notdef_outline=True)
    # 저작권·이름 정보는 그대로 남긴다.
    opts.name_IDs = ['*']
    font = TTFont(src, recalcTimestamp=False)
    s = subset.Subsetter(opts)
    s.populate(unicodes=cps)
    s.subset(font)
    font.flavor = 'woff2'
    tmp = FONTS / (name + '.tmp')
    font.save(tmp)
    if hashed:
        name += '-' + hashlib.sha256(tmp.read_bytes()).hexdigest()[:8]
    out = FONTS / (name + '.woff2')
    tmp.replace(out)
    return out


def font_slices(path, page_chars):
    """[(파일, unicode-range)]. 뒤에 있는 것이 우선한다. 마지막이 core."""
    from fontTools.ttLib import TTFont
    src = ROOT / path
    stem = src.stem[:8]
    have = set(TTFont(src, lazy=True).getBestCmap())
    ks, rare, other = [], [], []
    for c in sorted(have):
        if not 0xAC00 <= c <= 0xD7A3:
            other.append(c)
            continue
        try:
            chr(c).encode('euc_kr')
            ks.append(c)
        except UnicodeEncodeError:
            rare.append(c)
    places = {ord(c) for c in PLACES} & have
    ks = [c for c in ks if c not in places]
    groups = [rare[i:i + 1500] for i in range(0, len(rare), 1500)]
    groups += [ks[i:i + 450] for i in range(0, len(ks), 450)]
    groups += [g for g in (other, sorted(places)) if g]
    res = []
    for i, g in enumerate(groups):
        f = FONTS / f'{stem}-{i:02d}.woff2'
        if not f.exists():
            make_subset(src, g, f.stem)
        res.append((f, ranges(g)))
    core = make_core(path, page_chars, 'core')
    for old in FONTS.glob(f'{stem}-core-*.woff2'):
        if old != core[0]:
            old.unlink()
    return res + [core]


def make_core(path, chars, label):
    from fontTools.ttLib import TTFont
    src = ROOT / path
    cps = sorted((chars | set(range(0x20, 0x7F))) & set(TTFont(src, lazy=True).getBestCmap()))
    return make_subset(src, cps, f'{src.stem[:8]}-{label}', hashed=True), ranges(cps)


def optimize(t):
    t = restore(t)
    data = json.loads(re.search(r'<script id="published-archive-data"[^>]*>(.*?)</script>', t, re.S)[1])

    # 1. 지도 라이브러리
    t = re.sub(r'<link href="https://unpkg\.com/maplibre-gl@[^"]+" rel="stylesheet"\s*/?>', '', t)
    t = re.sub(r'<script src="https://unpkg\.com/maplibre-gl@[^"]+"></script>', '', t)
    started = "document.addEventListener('archive-map-ready',()=>{try{if(!window.maplibregl)throw Error();"
    if started not in t:
        t = once(t, started.replace('archive-map-ready', 'DOMContentLoaded'), started)

    # 달리는 로고의 동작 프레임 계산(약 30ms)도 첫 화면 다음으로 미룬다.
    skin = 'if(img.complete&&img.naturalWidth)initSkin();'
    if skin in t:
        t = once(t, skin, 'if(img.complete&&img.naturalWidth)requestAnimationFrame(()=>setTimeout(initSkin,0));')

    # 2. 첫 화면 목록: index.html의 orderedVisibleProjects/refreshProjectMap과 같은 순서와 모양
    def year(p):
        y = str(p.get('year') if p.get('year') is not None else '').strip()
        return int(y) if re.fullmatch(r'[0-9]{4}', y) else float('-inf')
    shown = sorted((p for p in data['projects'] if not p.get('studioHidden')), key=lambda p: -year(p))
    e = lambda v: html.escape(str(v or ''), quote=False)
    rows = ''.join(
        f'<button type="button" class="map-row"><span class="map-row-title">{e(p.get("title") or "UNTITLED")}</span>'
        f'<span class="map-row-year">{e(p.get("year"))}</span><span class="map-row-more">'
        f'{e(" · ".join(str(p[k]) for k in ("location", "typology", "teamType") if p.get(k)))}</span></button>'
        for p in shown)
    t = once(t, '<div id="map-list"></div>', f'<div id="map-list">{rows}</div>')
    t = once(t, 'id="map-count"></span>', f'id="map-count">{len(shown):02d}</span>')

    # 3. 글꼴
    chars = {ord(c) for c in re.sub(r'<style.*?</style>|<script(?! id="published).*?</script>', '', t, flags=re.S)}
    chars |= {ord(c) for c in json.dumps(data, ensure_ascii=False)}
    chars |= {ord(c) for c in '↑↗→↘↓↙←↖·×©상세보기지도에서찾을수없습니다'}
    FONTS.mkdir(parents=True, exist_ok=True)
    cache = {}
    home = re.sub(r'<[^>]*>', '', re.search(r'<section id="map-home".*?</section>', t, re.S)[0])
    first = {ord(c) for c in html.unescape(home) + '상세 보기 ↗↑'}
    first |= {ord(c) for k, v in (data.get('settings') or {}).items() if k.startswith('footer') for c in str(v)}

    def face(m):
        block, path = m[0], m['p']
        if path not in cache:
            cache[path] = font_slices(path, chars)
        parts = [f'url("assets/fonts/{f.name}") format("woff2");unicode-range:{r}' for f, r in cache[path]]
        if 'font-family:StudioCustomFont' in block:
            f, r = make_core(path, first, 'first')
            data64 = base64.b64encode(f.read_bytes()).decode()
            f.unlink()
            parts.append(f'url(data:font/woff2;base64,{data64}) format("woff2");unicode-range:{r}')
        head, tail = block.split(m['src'])
        # 첫 선언은 원래 블록 안에, 나머지는 같은 속성의 @font-face로 이어 붙인다.
        joined = (tail + head).join(parts)
        return f'{head}/*fast-font {path}*/{joined}/*/fast-font*/{tail}'

    t = re.sub(r'@font-face\{[^{}]*?(?P<src>url\("(?P<p>assets/works/[^"]+\.ttf)"\) format\("truetype"\))[^{}]*\}', face, t)

    # 프로젝트 데이터는 화면 뒤쪽(첫 스크립트 바로 앞)으로 옮겨 첫 화면이 기다리지 않게 한다.
    block = re.search(r'<script id="published-archive-data"[^>]*>.*?</script>\n?', t, re.S)[0]
    app = '<script>\n    const PUBLIC_ARCHIVE'
    t = once(once(t, block, ''), app, block.strip() + '\n' + app)

    # 4. 먼저 받을 것과 나중에 실행할 것
    head = f'<link rel="preload" href="{VENDOR}.js" as="script" fetchpriority="low">'
    head += '<link rel="preconnect" href="https://tiles.openfreemap.org" crossorigin>'
    t = re.sub(r'(<meta charset="UTF-8"\s*/?>)', lambda m: f'{m[1]}\n<!--fast-->{head}<!--/fast-->', t, count=1)
    boot = '''<script>(()=>{
const ready=()=>document.dispatchEvent(new Event('archive-map-ready'));
const css=document.createElement('link');css.rel='stylesheet';css.href='%(v)s.css';
const cssDone=new Promise(r=>{css.onload=css.onerror=r});
const load=()=>{document.head.prepend(css);const s=document.createElement('script');s.src='%(v)s.js';s.onload=()=>cssDone.then(ready);s.onerror=ready;document.head.append(s)};
// 첫 화면을 그린 다음에 지도를 시작한다. 뒤에 가려진 탭에서는 화면을 그리지 않으므로 바로 시작한다.
const start=()=>document.hidden?load():requestAnimationFrame(()=>setTimeout(load,0));
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',start);else start();
if('serviceWorker' in navigator&&window.isSecureContext){
let touched=false;for(const n of ['pointerdown','keydown','wheel','touchstart'])addEventListener(n,()=>{touched=true},{once:true,passive:true});
// 새로 게시된 내용이 있으면, 아직 아무것도 누르지 않은 경우에만 바로 새 화면으로 바꾼다.
navigator.serviceWorker.addEventListener('message',e=>{if(e.data==='archive-updated'&&!touched&&!location.hash&&performance.now()<8000&&!(Date.now()-sessionStorage.getItem('archive-reload')<60000)){sessionStorage.setItem('archive-reload',Date.now());location.reload()}});
addEventListener('load',()=>setTimeout(()=>navigator.serviceWorker.register('sw.js').catch(()=>{}),1500));
}})();</script>''' % {'v': VENDOR}
    i = t.rindex('</body>')
    return t[:i] + f'<!--fast-->{boot}<!--/fast-->' + t[i:]


if __name__ == '__main__':
    before = INDEX.read_text(encoding='utf-8')
    after = optimize(before)
    INDEX.write_text(after, encoding='utf-8', newline='\n')
    print('변경됨' if after != before else '변경 없음', len(before), '->', len(after))
