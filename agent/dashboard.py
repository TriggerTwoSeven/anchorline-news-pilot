"""Static dashboard (GitHub Pages /docs). Three views: Karthik, Family, Mr Anand."""
from __future__ import annotations
import json, os
from . import config

DOCS = os.path.join(os.path.dirname(__file__), "..", "docs")


def build_data(state, cfg):
    return {
        "generated": state.get("live", {}).get("at"),
        "cfg": {k: cfg[k] for k in ("starting_capital", "target_trades", "max_position_pct", "max_hold_days",
                                    "stop_loss_pct", "take_profit_pct", "cash_reserve_pct", "paused", "blocked_tickers",
                                    "avoid_themes", "pilot_start", "pilot_end", "min_confidence")},
        "overrides": state["overrides"], "live": state.get("live", {}), "equity": state["equity"],
        "trades": state["trades"], "sources": state["sources"], "costs": state["costs"],
        "rule_log": state["rule_log"], "mail_log": state["mail_log"][-30:], "lessons": state["lessons"][-40:],
        "families": config.FAMILIES, "cycles": state["cycles"][-30:],
    }


def write(state, cfg):
    os.makedirs(DOCS, exist_ok=True)
    data = build_data(state, cfg)
    with open(os.path.join(DOCS, "data.json"), "w") as f:
        json.dump(data, f)
    blob = json.dumps(data).replace("</", "<\\/")
    with open(os.path.join(DOCS, "index.html"), "w") as f:
        f.write(PAGE.replace("/*DATA*/null", blob))


PAGE = r"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Anchorline Capital — News-Driven Pilot</title>
<style>
:root{--bg:#f6f4ee;--ink:#14213d;--mut:#6b7280;--card:#fff;--line:#e3dfd3;--up:#157347;--dn:#b42318;--acc:#14213d}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.45 -apple-system,Segoe UI,Roboto,sans-serif}
header{background:var(--acc);color:#fff;padding:16px 24px;display:flex;gap:24px;align-items:center;flex-wrap:wrap}
header h1{font-size:18px;margin:0;font-weight:600;letter-spacing:.3px}header small{opacity:.7}
nav{display:flex;gap:6px;margin-left:auto}nav a{color:#fff;text-decoration:none;padding:7px 14px;border-radius:6px;border:1px solid #ffffff44}
nav a.on{background:#fff;color:var(--acc)}
main{max-width:1180px;margin:0 auto;padding:22px}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin-bottom:18px}
.kpi,.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px}
.kpi b{display:block;font-size:22px;margin-top:2px}.kpi span{color:var(--mut);font-size:12px;text-transform:uppercase;letter-spacing:.5px}
.card{margin-bottom:18px}.card h2{font-size:14px;margin:0 0 10px;text-transform:uppercase;letter-spacing:.6px;color:var(--mut)}
table{width:100%;border-collapse:collapse}th,td{text-align:left;padding:7px 8px;border-bottom:1px solid var(--line);vertical-align:top}
th{font-size:11px;text-transform:uppercase;color:var(--mut);letter-spacing:.5px}td.n,th.n{text-align:right;font-variant-numeric:tabular-nums}
.up{color:var(--up)}.dn{color:var(--dn)}.pill{padding:2px 8px;border-radius:99px;font-size:11px;background:#eee}
.pill.open{background:#e0ecff}.pill.closed{background:#e6f4ea}.pill.pending,.pill.closing{background:#fff4d6}
.reason{max-width:420px;color:#333}select{padding:6px 10px;border-radius:6px;border:1px solid var(--line);font-size:14px}
.note{color:var(--mut);font-size:12px}svg{width:100%;height:220px}
.landing{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:14px}
.landing a{display:block;text-decoration:none;color:inherit}.landing .card:hover{border-color:var(--acc)}
.scroll{overflow-x:auto}
</style></head><body>
<header><h1>Anchorline Capital <small>News-Driven Pilot · paper account · not investment advice</small></h1>
<nav id="nav"></nav></header><main id="app"></main>
<script>
const D=/*DATA*/null;
const $=s=>document.querySelector(s), fm=(n,d=0)=>n==null?'–':Number(n).toLocaleString('en-US',{minimumFractionDigits:d,maximumFractionDigits:d});
const usd=(n,d=0)=>(n<0?'-':'')+'$'+fm(Math.abs(n),d), pc=(n,d=2)=>(n>=0?'+':'')+fm(n*100,d)+'%', cls=n=>n>=0?'up':'dn';
const esc=s=>String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const eq=D.live.equity??D.cfg.starting_capital, cap=D.cfg.starting_capital, pnl=eq-cap;
const closed=D.trades.filter(t=>t.status==='closed'), open_=D.trades.filter(t=>['open','closing','pending'].includes(t.status));
const wins=closed.filter(t=>t.pnl>0).length;
const kpi=(l,v,c='')=>`<div class="kpi"><span>${l}</span><b class="${c}">${v}</b></div>`;
function chart(series,color='#14213d'){
  if(series.length<2) return '<p class="note">Chart appears after the first trading cycles.</p>';
  const W=1000,H=220,p=28,xs=series.map((_,i)=>p+i*(W-2*p)/(series.length-1));
  const lo=Math.min(...series),hi=Math.max(...series),r=(hi-lo)||1;
  const ys=series.map(v=>H-p-(v-lo)/r*(H-2*p));
  return `<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none"><polyline fill="none" stroke="${color}" stroke-width="2" points="${xs.map((x,i)=>x.toFixed(1)+','+ys[i].toFixed(1))}"/>
  <text x="${p}" y="14" font-size="12" fill="#6b7280">${usd(hi)}</text><text x="${p}" y="${H-6}" font-size="12" fill="#6b7280">${usd(lo)}</text></svg>`;
}
function posTable(scale=1){
  const ps=D.live.positions||[]; if(!ps.length) return '<p class="note">No open positions.</p>';
  return `<table><tr><th>Stock</th><th class="n">Shares</th><th class="n">Avg cost</th><th class="n">Price</th><th class="n">Value</th><th class="n">P/L</th></tr>`+
  ps.map(p=>`<tr><td><b>${p.symbol}</b></td><td class="n">${fm(p.qty*scale,scale<1?2:0)}</td><td class="n">${usd(p.avg,2)}</td><td class="n">${usd(p.price,2)}</td><td class="n">${usd(p.value*scale)}</td><td class="n ${cls(p.pl)}">${usd(p.pl*scale)} (${pc(p.plpc)})</td></tr>`).join('')+'</table>';
}
function landing(){return `<div class="landing">
 <a href="#karthik"><div class="card"><h2>Karthik · Investment head</h2><b>Every trade, its reason and news link, source trust, daily running cost.</b></div></a>
 <a href="#family"><div class="card"><h2>Client family view</h2><b>One family's share of the portfolio (representative view for all 14).</b></div></a>
 <a href="#anand"><div class="card"><h2>Mr Anand · Owner</h2><b>Headline summary of how the portfolio is doing.</b></div></a></div>
 <div class="kpis">${kpi('Portfolio value',usd(eq))}${kpi('Return since start',pc(pnl/cap),cls(pnl))}${kpi('Completed trades',closed.length+' / '+D.cfg.target_trades)}</div>`}
function anand(){
 const today=D.equity.length?D.equity.filter(e=>e.t.slice(0,10)===D.equity[D.equity.length-1].t.slice(0,10)):[];
 const dchg=today.length>1?today[today.length-1].equity/today[0].equity-1:0;
 return `<div class="kpis">${kpi('Portfolio value',usd(eq))}${kpi('Total return',pc(pnl/cap),cls(pnl))}${kpi('Profit / loss',usd(pnl),cls(pnl))}
 ${kpi("Today's move",pc(dchg),cls(dchg))}${kpi('Cash',usd(D.live.cash||0))}${kpi('Win rate',closed.length?fm(wins/closed.length*100)+'%':'–')}
 ${kpi('Trades done',closed.length+' / '+D.cfg.target_trades)}${kpi('Open positions',open_.length)}</div>
 <div class="card"><h2>Portfolio value</h2>${chart(D.equity.map(e=>e.equity))}</div>
 <div class="card"><h2>Holdings now</h2>${posTable()}</div>
 <div class="card"><h2>Best and worst closed trades</h2>${tradesMini(closed.slice().sort((a,b)=>b.pnl-a.pnl).filter((_,i,a)=>i<3||i>=a.length-3))}</div>`}
function tradesMini(ts){if(!ts.length)return '<p class="note">No completed trades yet.</p>';
 return '<table><tr><th>Stock</th><th>Outcome</th><th class="n">P/L</th></tr>'+ts.map(t=>`<tr><td><b>${t.ticker}</b></td><td>${esc(t.headline).slice(0,90)}</td><td class="n ${cls(t.pnl)}">${usd(t.pnl)} (${pc(t.pnl_pct)})</td></tr>`).join('')+'</table>'}
function family(){
 const id=+(sessionStorage.fam||0), [name,share]=D.families[id], f=share/100;
 const sel=`<select onchange="sessionStorage.fam=this.value;render()">${D.families.map((x,i)=>`<option value="${i}" ${i==id?'selected':''}>${x[0]} (${x[1]}% share)</option>`).join('')}</select>`;
 const my=eq*f, inv=cap*f, mypl=my-inv;
 return `<div class="card"><h2>Viewing</h2>${sel} <span class="note">Ownership shares are an assumption for this representative view (14 families, total 100%).</span></div>
 <div class="kpis">${kpi('Your share of portfolio',share+'%')}${kpi('Current value',usd(my))}${kpi('Invested',usd(inv))}${kpi('Profit / loss',usd(mypl),cls(mypl))}${kpi('Return',pc(pnl/cap),cls(pnl))}</div>
 <div class="card"><h2>Your value over time</h2>${chart(D.equity.map(e=>e.equity*f),'#157347')}</div>
 <div class="card"><h2>What your money is invested in today</h2>${posTable(f)}<p class="note">Cash held for you: ${usd((D.live.cash||0)*f)}</p></div>
 <div class="card"><h2>Recent completed trades (your share)</h2>${closed.length?'<table><tr><th>Stock</th><th>Why we bought</th><th class="n">Your P/L</th></tr>'+closed.slice(-10).reverse().map(t=>`<tr><td><b>${t.ticker}</b></td><td class="reason">${esc(t.reason)}</td><td class="n ${cls(t.pnl)}">${usd(t.pnl*f,2)}</td></tr>`).join('')+'</table>':'<p class="note">No completed trades yet.</p>'}</div>`}
function karthik(){
 const days=Object.keys(D.costs).sort(), tot=days.reduce((a,d)=>a+D.costs[d].llm_usd+D.costs[d].infra_usd,0);
 const tr=D.trades.slice().reverse();
 return `<div class="kpis">${kpi('Portfolio value',usd(eq))}${kpi('Return',pc(pnl/cap),cls(pnl))}${kpi('Trades (closed / open)',closed.length+' / '+open_.length)}
 ${kpi('Win rate',closed.length?fm(wins/closed.length*100)+'%':'–')}${kpi('Running cost to date',usd(tot,2))}${kpi('Status',D.cfg.paused?'PAUSED':'Active')}</div>
 <div class="card"><h2>Every trade</h2><div class="scroll"><table><tr><th>ID</th><th>Stock</th><th>Status</th><th class="n">Qty</th><th class="n">In</th><th class="n">Out</th><th class="n">P/L</th><th>Reason &amp; source</th><th>Exit</th></tr>`+
 (tr.map(t=>`<tr><td>${t.id}</td><td><b>${t.ticker}</b><div class="note">${(t.opened_at||'').replace('T',' ').slice(0,16)}</div></td><td><span class="pill ${t.status}">${t.status}</span></td>
 <td class="n">${t.qty}</td><td class="n">${usd(t.entry_price,2)}</td><td class="n">${t.exit_price?usd(t.exit_price,2):'–'}</td>
 <td class="n ${t.pnl!=null?cls(t.pnl):''}">${t.pnl!=null?usd(t.pnl)+' ('+pc(t.pnl_pct)+')':'–'}</td>
 <td class="reason">${esc(t.reason)}<div class="note">conf ${fm(t.confidence*100)}% · trust ${t.trust} · <a href="${esc(t.source_url)}" target="_blank" rel="noopener">${esc(t.source)}: ${esc(t.headline).slice(0,70)}</a></div></td>
 <td>${esc(t.exit_reason||'')}</td></tr>`).join('')||'<tr><td colspan="9" class="note">No trades yet.</td></tr>')+`</table></div></div>
 <div class="card"><h2>Cost of running the system, per day</h2><table><tr><th>Day</th><th class="n">AI calls</th><th class="n">Tokens in/out</th><th class="n">AI cost</th><th class="n">Hosting</th><th class="n">Total</th></tr>`+
 (days.reverse().map(d=>{const c=D.costs[d];return `<tr><td>${d}</td><td class="n">${c.calls}</td><td class="n">${fm(c.tokens_in)} / ${fm(c.tokens_out)}</td><td class="n">${usd(c.llm_usd,3)}</td><td class="n">${usd(c.infra_usd,2)}</td><td class="n"><b>${usd(c.llm_usd+c.infra_usd,3)}</b></td></tr>`}).join('')||'<tr><td colspan="6" class="note">No cost data yet.</td></tr>')+`</table></div>
 <div class="card"><h2>Source trust (learned from closed trades)</h2><table><tr><th>Source</th><th class="n">Trust</th><th class="n">Trades</th><th class="n">Wins</th><th class="n">Losses</th><th class="n">Avg return</th></tr>`+
 (Object.entries(D.sources).sort((a,b)=>b[1].trust-a[1].trust).map(([k,s])=>`<tr><td>${esc(k)}</td><td class="n"><b>${s.trust}</b></td><td class="n">${s.n}</td><td class="n">${s.wins}</td><td class="n">${s.losses}</td><td class="n">${s.n?pc(s.pnl_pct_sum/s.n):'–'}</td></tr>`).join('')||'<tr><td colspan="6" class="note">Sources start at trust 1.0 and move after each closed trade.</td></tr>')+`</table>
 ${D.lessons.length?'<p class="note">'+D.lessons.slice(-5).reverse().map(l=>esc(l.note)).join('<br>')+'</p>':''}</div>
 <div class="card"><h2>Rules in force</h2><p>Max ${fm(D.cfg.max_position_pct*100)}% per stock · sell within ${D.cfg.max_hold_days} trading days · stop ${fm(D.cfg.stop_loss_pct*100,1)}% · target +${fm(D.cfg.take_profit_pct*100,1)}% · cash reserve ${fm(D.cfg.cash_reserve_pct*100)}% · min confidence ${D.cfg.min_confidence}</p>
 ${D.rule_log.length?'<table><tr><th>When</th><th>Email</th><th>Applied</th></tr>'+D.rule_log.slice().reverse().map(r=>`<tr><td>${r.at.replace('T',' ').slice(0,16)}</td><td>${esc(r.subject)}</td><td>${esc(JSON.stringify(r.applied))}</td></tr>`).join('')+'</table>':'<p class="note">No rule-change emails received yet.</p>'}</div>
 <div class="card"><h2>Inbox log</h2>${D.mail_log.length?'<table>'+D.mail_log.slice().reverse().map(m=>`<tr><td>${m.at.replace('T',' ').slice(0,16)}</td><td>${esc(m.from)}</td><td>${esc(m.subject)}</td><td>${esc(m.result)}</td></tr>`).join('')+'</table>':'<p class="note">No emails processed yet.</p>'}</div>`}
const views={'':landing,anand,family,karthik};
function render(){const h=location.hash.slice(1);$('#nav').innerHTML=[['karthik','Karthik'],['family','Family'],['anand','Mr Anand']].map(([k,l])=>`<a href="#${k}" class="${h==k?'on':''}">${l}</a>`).join('');
 $('#app').innerHTML=(views[h]||landing)()+`<p class="note">Updated ${D.generated||'not yet'} UTC · paper-trading account, pretend money · prices are real · learning exercise, not investment advice.</p>`}
addEventListener('hashchange',render);render();
</script></body></html>"""
