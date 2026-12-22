import json, random, time, threading, secrets, os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

rooms = {}
lock = threading.RLock()
cats = ["Nombre","Apellido","Animal","Ciudad o país","Comida","Objeto","Color","Profesión"]
def advance(r):
    if r["phase"] == "play" and time.time() >= r["end"]:
        r["phase"] = "review"
        r["reason"] = "Tiempo agotado"
def state(r, token):
    advance(r)
    p = r["players"][token]
    out = {"phase":r["phase"],"round":r["round"],"letter":r["letter"],
           "cats":cats,"host":token==r["host"],"end":r["end"],"now":time.time(),
           "reason":r["reason"],"answers":p["answers"],
           "players":[{"name":v["name"],"score":v["score"],
             "answers":v["answers"] if r["phase"] in ("review","rank") else []}
             for v in r["players"].values()]}
    return out
def norm(s): return s.strip().casefold()
def points(r):
    ps=list(r["players"].values())
    for i,p in enumerate(ps):
        for j,a in enumerate(p["answers"]):
            if a.strip().casefold().startswith(r["letter"].casefold()):
                yield i,j,5 if any(k!=i and norm(q["answers"][j])==norm(a) for k,q in enumerate(ps)) else 10
def action(d):
    op=d.get("op")
    if op in ("create","join"):
        name=str(d.get("name","")).strip()[:24]
        if not name: raise ValueError("Escribe tu nombre")
        if op=="create":
            while True:
                code=''.join(random.choices("ABCDEFGHJKLMNPQRSTUVWXYZ23456789",k=5))
                if code not in rooms: break
            r={"players":{},"phase":"lobby","round":0,"letter":"","end":0,"reason":"","host":""}
            rooms[code]=r
        else:
            code=str(d.get("code","")).upper().strip()
            r=rooms.get(code)
            if not r: raise ValueError("Sala no encontrada")
            if r["phase"]!="lobby": raise ValueError("La partida ya ha empezado")
        if len(r["players"])>=20: raise ValueError("Sala llena")
        token=secrets.token_urlsafe(24)
        r["players"][token]={"name":name,"score":0,"answers":[""]*len(cats)}
        if not r["host"]: r["host"]=token
        return {"code":code,"token":token,"state":state(r,token)}
    code=str(d.get("code","")).upper()
    r=rooms.get(code); token=d.get("token")
    if not r or token not in r["players"]: raise ValueError("Sesión no válida")
    advance(r)
    p=r["players"][token]
    if op=="state": pass
    elif op=="start":
        if token!=r["host"] or r["phase"] not in ("lobby","rank"): raise ValueError("No permitido")
        if len(r["players"])<2: raise ValueError("Se necesitan dos jugadores")
        r["round"]+=1
        old=r["letter"]
        r["letter"]=random.choice([c for c in "ABCDEFGHIJLMNOPQRSTUV" if c!=old])
        r["phase"]="play"; r["end"]=time.time()+60; r["reason"]=""
        for q in r["players"].values(): q["answers"]=[""]*len(cats)
    elif op=="answer":
        if r["phase"]=="play":
            a=d.get("answers",[])
            if isinstance(a,list) and len(a)==len(cats):
                p["answers"]=[str(x)[:80] for x in a]
    elif op=="stop":
        if r["phase"]=="play":
            r["phase"]="review"; r["reason"]=p["name"]+" dijo ¡Alto el fuego!"
    elif op=="score":
        if token!=r["host"] or r["phase"]!="review": raise ValueError("No permitido")
        ps=list(r["players"].values())
        vals=d.get("values",[])
        if len(vals)!=len(ps) or any(len(row)!=len(cats) for row in vals): raise ValueError("Puntuación inválida")
        for q,row in zip(ps,vals): q["score"]+=sum(v for v in row if v in (0,5,10))
        r["phase"]="rank"
    else: raise ValueError("Acción desconocida")
    s=state(r,token)
    if r["phase"]=="review":
        matrix=[[0]*len(cats) for _ in r["players"]]
        for i,j,v in points(r): matrix[i][j]=v
        s["points"]=matrix
    return {"state":s}
HTML=r"""<!doctype html><html lang="es"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Alto el Fuego Online</title>
<style>body{font:16px system-ui;background:#fff7ed;color:#30251d;max-width:680px;margin:auto;padding:20px}h1{color:#b42318}button,input,select{font:inherit;padding:12px;border-radius:10px;border:1px solid #d5c4b5}input,select{box-sizing:border-box;width:100%;margin:5px 0;background:white;color:#222}button{background:#b42318;color:white;border:0;font-weight:bold;cursor:pointer;margin:6px 0;width:100%}section{background:white;border:1px solid #e4d6c6;border-radius:15px;padding:16px;margin:12px 0}.letter{font-size:72px;color:#b42318;text-align:center;font-weight:900}.muted{color:#685a4e}label{display:block;margin-top:8px}#err{color:#b42318} .row{display:flex;justify-content:space-between;gap:12px;align-items:center} .code{font-size:30px;font-weight:bold;letter-spacing:5px}</style>
<h1>🔥 Alto el Fuego Online</h1><div id="err" role="alert"></div><main id="app"></main>
<script>
const app=document.querySelector('#app'),err=document.querySelector('#err');
let code='',token='',s=null,phase='',round=0,answers=[],busy=false,offset=0;
const esc=x=>String(x).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
async function api(op,extra={}){let res=await fetch('/api',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({op,code,token,...extra})});let d=await res.json();if(d.error)throw Error(d.error);return d}
function home(){app.innerHTML=`<section><label>Tu nombre</label><input id="name" maxlength="24" placeholder="Nombre"><button id="create">Crear sala</button><label>Código de sala</label><input id="joincode" maxlength="5" placeholder="ABCDE"><button id="join">Entrar en sala</button></section>`;document.querySelector('#create').onclick=()=>enter('create');document.querySelector('#join').onclick=()=>enter('join')}
async function enter(op){try{let d=await api(op,{name:document.querySelector('#name').value,code:document.querySelector('#joincode').value});code=d.code;token=d.token;err.textContent='';apply(d.state)}catch(e){err.textContent=e.message}}
function apply(n){s=n;offset=n.now*1000-Date.now();if(phase!==n.phase||round!==n.round){phase=n.phase;round=n.round;render()}else if(phase==='lobby'||phase==='rank'){render()}}
async function act(op,extra={}){try{let d=await api(op,extra);err.textContent='';apply(d.state)}catch(e){err.textContent=e.message}}
function render(){
if(!s)return;
if(s.phase==='lobby'){app.innerHTML=`<section><div>Sala</div><div class="code">${code}</div><p>Comparte este código con tus amigos.</p><h3>Jugadores (${s.players.length})</h3>${s.players.map(p=>`<p>👤 ${esc(p.name)}</p>`).join('')}${s.host?'<button id="start">Empezar partida</button>':'<p>Esperando al anfitrión…</p>'}</section>`;if(s.host)document.querySelector('#start').onclick=()=>act('start');}
if(s.phase==='play'){answers=[...s.answers];app.innerHTML=`<section><div class="muted">Ronda ${s.round}</div><div class="letter">${s.letter}</div><h2 id="clock"></h2>${s.cats.map((c,i)=>`<label>${esc(c)}</label><input data-i="${i}" autocomplete="off" value="${esc(answers[i])}">`).join('')}<button id="stop">✋ ¡ALTO EL FUEGO!</button></section>`;app.querySelectorAll('[data-i]').forEach(e=>e.oninput=()=>{answers[+e.dataset.i]=e.value});document.querySelector('#stop').onclick=async()=>{await api('answer',{answers});await act('stop')};tick()}
if(s.phase==='review'){app.innerHTML=`<section><h2>Revisión · ${s.letter}</h2><p>${esc(s.reason)}</p><p>10 puntos única, 5 repetida, 0 incorrecta. El anfitrión puede corregir los puntos.</p>${s.players.map((p,i)=>`<h3>${esc(p.name)}</h3>${s.cats.map((c,j)=>`<div class="row"><span>${esc(c)}: <b>${esc(p.answers[j]||'—')}</b></span>${s.host?`<select style="width:85px" data-score="${i},${j}">${[0,5,10].map(v=>`<option ${s.points[i][j]===v?'selected':''}>${v}</option>`).join('')}</select>`:''}</div>`).join('')}`).join('')}${s.host?'<button id="confirm">Confirmar puntos</button>':'<p>Esperando la revisión…</p>'}</section>`;if(s.host)document.querySelector('#confirm').onclick=()=>{let values=s.players.map(()=>s.cats.map(()=>0));app.querySelectorAll('[data-score]').forEach(e=>{let [i,j]=e.dataset.score.split(',').map(Number);values[i][j]=+e.value});act('score',{values})}}
if(s.phase==='rank'){app.innerHTML=`<section><h2>🏆 Clasificación</h2>${[...s.players].sort((a,b)=>b.score-a.score).map((p,i)=>`<p>${i+1}. ${esc(p.name)} — <b>${p.score} puntos</b></p>`).join('')}${s.host?'<button id="start">Siguiente ronda</button>':'<p>Esperando siguiente ronda…</p>'}</section>`;if(s.host)document.querySelector('#start').onclick=()=>act('start')}
}
function tick(){let el=document.querySelector('#clock');if(el&&s)el.textContent='⏱️ '+Math.max(0,Math.ceil((s.end*1000-Date.now()-offset)/1000))+' segundos'}
setInterval(tick,200);
setInterval(async()=>{if(!token||busy)return;busy=true;try{let d=await api(phase==='play'?'answer':'state',phase==='play'?{answers}:{});apply(d.state)}catch(e){err.textContent='Conexión: '+e.message}finally{busy=false}},800);
home();
</script></html>"""
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.send_header("Content-Type","text/html; charset=utf-8"); self.end_headers(); self.wfile.write(HTML.encode())
    def do_POST(self):
        try:
            n=int(self.headers.get("Content-Length",0))
            if n>10000: raise ValueError("Solicitud demasiado grande")
            d=json.loads(self.rfile.read(n))
            with lock: result=action(d)
        except (ValueError,KeyError,TypeError) as e: result={"error":str(e)}
        self.send_response(200); self.send_header("Content-Type","application/json; charset=utf-8"); self.end_headers(); self.wfile.write(json.dumps(result).encode())
    def log_message(self,*args): pass
if __name__=="__main__":
    ThreadingHTTPServer(("0.0.0.0",int(os.environ.get("PORT",8000))),Handler).serve_forever()
