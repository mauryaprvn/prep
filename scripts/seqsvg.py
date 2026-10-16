"""Hand-style SVG sequence diagrams, matching chat 03-send-and-ack.svg."""
import html
SANS='ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, &quot;Segoe UI&quot;, sans-serif'
MONO='ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace'
MW=7.25   # mono 12px char width
SW=7.0    # sans 13px char width

def wrap(text, maxw, cw):
    words=text.split(' '); lines=[]; cur=''
    for w in words:
        t=(cur+' '+w) if cur else w
        if len(t)*cw<=maxw or not cur: cur=t
        else: lines.append(cur); cur=w
    lines.append(cur); return lines

def esc(s): return html.escape(s)

def render(path, title, desc, parts, steps, zone=None, W=1200, legend_extra=None,
           push_label='push to a listener or device; the sender does not wait'):
    """parts: list of (key, title, sub, kind) kind in hd|dev|ext.
    steps: ('call'|'ret'|'push'|'wake', a, b, label) | ('self', a, label)
           | ('note', [keys], text[, maxw]) | ('alt', label) | ('else', label) | ('end',) | ('phase', label)"""
    n=len(parts)
    hwid=min(170, int((W-60)/n)-14)
    x0=30+hwid/2; x1=W-30-hwid/2
    X={p[0]: x0+i*(x1-x0)/(n-1) for i,p in enumerate(parts)}
    htop=78 if zone else 60
    hbot=htop+50
    bg=[]; fg=[]; used=set(); num=0
    def t(x,y,s,cls,anchor='middle',layer=None):
        (layer if layer is not None else fg).append(f'  <text class="{cls}" x="{x:.0f}" y="{y:.0f}" text-anchor="{anchor}">{esc(s)}</text>')
    y=hbot+24
    altstack=[]
    span_all=(min(X.values())-hwid/2+6, max(X.values())+hwid/2-6)
    for st in steps:
        k=st[0]
        if k in ('call','ret','push','wake'):
            _,a,b,label=st; used.add(k); num+=1
            xa,xb=X[a],X[b]; d=1 if xb>xa else -1
            span=abs(xb-xa)-50
            lines=label.split('\n') if '\n' in label else ([label] if len(label)*MW<=span else wrap(label, max(span,250), MW))
            y+=16*len(lines)+10
            mk={'push':'aP','wake':'aW'}.get(k,'aC')
            fg.append(f'  <line class="{k}" x1="{xa:.0f}" y1="{y}" x2="{xb-d*3:.0f}" y2="{y}" marker-end="url(#{mk})"/>')
            fill={'push':'#9a4d30','wake':'#78716c'}.get(k,'#44403c')
            fg.append(f'  <circle cx="{xa:.0f}" cy="{y}" r="11" fill="{fill}"/>'); t(xa,y+4,str(num),'num')
            cls='mP' if k=='push' else 'm'
            for i,l in enumerate(lines):
                ly=y-9-16*(len(lines)-1-i)
                if max(len(q) for q in lines)*MW<=span: t((xa+xb)/2,ly,l,cls)
                else: t(xa+d*17,ly,l,cls,'start' if d>0 else 'end')
            y+=14
        elif k=='self':
            _,a,label=st; used.add('call'); num+=1
            xa=X[a]; lines=wrap(label, min(260, W-40-xa-50), MW)
            y+=14
            h=max(26,16*len(lines)+8)
            fg.append(f'  <path class="call" d="M{xa:.0f},{y} H{xa+40:.0f} V{y+h} H{xa+4:.0f}" fill="none" marker-end="url(#aC)"/>')
            fg.append(f'  <circle cx="{xa:.0f}" cy="{y}" r="11" fill="#44403c"/>'); t(xa,y+4,str(num),'num')
            for i,l in enumerate(lines): t(xa+50,y+14+16*i,l,'m','start')
            y+=h+14
        elif k=='note':
            keys,text=st[1],st[2]; maxw=st[3] if len(st)>3 else 440
            lines=[]
            for part in text.split('\n'): lines+=wrap(part, maxw-20, SW)
            w=max(len(l) for l in lines)*SW+28
            cx=sum(X[q] for q in keys)/len(keys)
            if len(keys)>1: w=max(w, abs(X[keys[-1]]-X[keys[0]])+60)
            cx=min(max(cx, 20+w/2), W-20-w/2)
            y+=8; h=12+18*len(lines)
            fg.append(f'  <rect class="note" x="{cx-w/2:.0f}" y="{y}" width="{w:.0f}" height="{h}" rx="5"/>')
            for i,l in enumerate(lines): t(cx,y+21+18*i,l,'n')
            y+=h+6
        elif k=='alt':
            y+=12; altstack.append(y)
            t(span_all[0]+10,y+17,'alt','fr','start'); t(span_all[0]+40,y+17,st[1],'frl','start')
            y+=22
        elif k=='else':
            y+=10
            fg.append(f'  <line class="frs" x1="{span_all[0]:.0f}" y1="{y}" x2="{span_all[1]:.0f}" y2="{y}"/>')
            t(span_all[0]+40,y+17,st[1],'frl','start'); y+=22
        elif k=='end':
            y+=10; top=altstack.pop()
            bg.append(f'  <rect class="frame" x="{span_all[0]:.0f}" y="{top}" width="{span_all[1]-span_all[0]:.0f}" height="{y-top}" rx="6"/>')
            y+=4
        elif k=='phase':
            y+=22
            fg.append(f'  <line x1="20" y1="{y}" x2="{W-20}" y2="{y}" stroke="#d6d3d1" stroke-width="1"/>')
            fg.append(f'  <rect x="20" y="{y-11}" width="{len(st[1])*7.6+20:.0f}" height="22" rx="4" fill="#fff"/>')
            t(30,y+4,st[1],'ph','start'); y+=6
    bot=y+20
    H=bot+60
    head=[]
    if zone:
        a,b,label=zone
        zx=X[a]-hwid/2-14; zw=X[b]+hwid/2+14-zx
        head.append(f'  <rect class="zone" x="{zx:.0f}" y="56" width="{zw:.0f}" height="{bot-56+6}" rx="10"/>')
        head.append(f'  <text class="z" x="{zx+zw/2:.0f}" y="71" text-anchor="middle">{esc(label)}</text>')
    for key,tt,sub,kind in parts:
        x=X[key]
        head.append(f'  <line class="life" x1="{x:.0f}" y1="{hbot}" x2="{x:.0f}" y2="{bot}"/>')
        head.append(f'  <rect class="{kind}" x="{x-hwid/2:.0f}" y="{htop}" width="{hwid}" height="50" rx="8"/>')
        if sub:
            head.append(f'  <text class="t" x="{x:.0f}" y="{htop+21}" text-anchor="middle">{esc(tt)}</text>')
            head.append(f'  <text class="s" x="{x:.0f}" y="{htop+40}" text-anchor="middle">{esc(sub)}</text>')
        else:
            head.append(f'  <text class="t" x="{x:.0f}" y="{htop+30}" text-anchor="middle">{esc(tt)}</text>')
    # legend
    ly=bot+38; lx=40; leg=[]
    items=[('call','call','aC'),('ret','value the call returns','aC'),('push',push_label,'aP'),('wake','OS notification','aW')]
    for k,txt,mk in items:
        if k in used:
            leg.append(f'  <line class="{k}" x1="{lx}" y1="{ly}" x2="{lx+60}" y2="{ly}" marker-end="url(#{mk})"/>')
            leg.append(f'  <text class="lg" x="{lx+72}" y="{ly+4}">{esc(txt)}</text>')
            lx+=72+len(txt)*7+40
    svg=f'''<svg xmlns="http://www.w3.org/2000/svg" xml:space="preserve" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-labelledby="title desc">
  <title id="title">{esc(title)}</title>
  <desc id="desc">{esc(desc)}</desc>
  <defs>
    <style>
      text {{ white-space: pre; }}
      .h {{ fill: #44403c; font-family: {SANS}; font-size: 20px; font-weight: 600; }}
      .t {{ fill: #44403c; font-family: {SANS}; font-size: 14px; font-weight: 600; }}
      .s {{ fill: #78716c; font-family: {SANS}; font-size: 12px; }}
      .z {{ fill: #78716c; font-family: {SANS}; font-size: 12px; font-weight: 700; letter-spacing: 1px; }}
      .ph {{ fill: #57534e; font-family: {SANS}; font-size: 13px; font-weight: 700; }}
      .fr {{ fill: #44403c; font-family: {SANS}; font-size: 12px; font-weight: 700; }}
      .frl {{ fill: #57534e; font-family: {MONO}; font-size: 12px; }}
      .m {{ fill: #44403c; font-family: {MONO}; font-size: 12px; }}
      .mP {{ fill: #9a4d30; font-family: {MONO}; font-size: 12px; font-weight: 600; }}
      .n {{ fill: #44403c; font-family: {SANS}; font-size: 13px; }}
      .num {{ fill: #fff; font-family: {SANS}; font-size: 12px; font-weight: 700; }}
      .lg {{ fill: #44403c; font-family: {SANS}; font-size: 13px; }}
      .hd {{ fill: #fff; stroke: #78716c; stroke-width: 1.5; }}
      .dev {{ fill: #f5f5f4; stroke: #78716c; stroke-width: 1.5; }}
      .ext {{ fill: #fff; stroke: #a8a29e; stroke-width: 1.5; stroke-dasharray: 6 4; }}
      .life {{ stroke: #d6d3d1; stroke-width: 1.5; stroke-dasharray: 5 5; }}
      .call {{ stroke: #44403c; stroke-width: 1.6; }}
      .ret {{ stroke: #44403c; stroke-width: 1.6; stroke-dasharray: 6 4; }}
      .push {{ stroke: #9a4d30; stroke-width: 2.2; }}
      .wake {{ stroke: #78716c; stroke-width: 2; stroke-dasharray: 2 4; }}
      .note {{ fill: #fbf6ee; stroke: #d6c9b4; stroke-width: 1; }}
      .zone {{ fill: #fafaf9; stroke: #e7e5e4; stroke-width: 1; }}
      .frame {{ fill: none; stroke: #a8a29e; stroke-width: 1.2; }}
      .frs {{ stroke: #a8a29e; stroke-width: 1.2; stroke-dasharray: 6 4; }}
    </style>
    <marker id="aC" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="#44403c"/></marker>
    <marker id="aP" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="9" markerHeight="9" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10" fill="none" stroke="#9a4d30" stroke-width="2"/></marker>
    <marker id="aW" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="9" markerHeight="9" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10" fill="none" stroke="#78716c" stroke-width="2"/></marker>
  </defs>
  <rect x="0" y="0" width="{W}" height="{H}" fill="#fff"/>
  <text class="h" x="30" y="38">{esc(title)}</text>
'''+'\n'.join(head+bg+fg+leg)+'\n</svg>\n'
    open(path,'w').write(svg)
    return num
