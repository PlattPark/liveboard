
const $ = id => document.getElementById(id);
let prev = {}, prevKick = {}, odo = 1080448;
setInterval(function(){ if(!window.__LIVE){ var o=$('odo'); if(o){
  /* audited count through Sep 10 2026, advancing at the audited 2026 average (292.6 pints/day) */
  var mins=(Date.now()-new Date('2026-09-11T00:00:00-06:00').getTime())/60000;
  o.textContent=Math.floor(1080448 + Math.max(0,mins)*0.203188).toLocaleString();
} } }, 15000);
(function(){ var o=$('odo'); if(o&&!window.__LIVE){ var mins=(Date.now()-new Date('2026-09-11T00:00:00-06:00').getTime())/60000; o.textContent=Math.floor(1080448+Math.max(0,mins)*0.203188).toLocaleString(); } })();
const HOUSE = [
  'Every beer brewed 40 feet from your glass',
  '1875 S Pearl St · Platt Park, Denver',
  'Order everything right here at the bar',
  'To-go food + pickup: Gates window on the sidewalk',
  'Crowlers to go · any tank, sealed at the bar',
  'Dog friendly patio · water bowls on request',
  'Family owned on South Pearl since 2014'
];
let houseIx = 0; /* wire ticker owns railMsg now */
let spotIx = -1;
function celebrateKick(name){
  const f=document.createElement('div'); f.className='kickflash'; document.body.appendChild(f);
  const st=document.createElement('div'); st.className='kickstamp';
  st.innerHTML=`Tank kicked<small>${name}</small>`; document.body.appendChild(st);
  setTimeout(()=>{f.remove();st.remove();},2200);
}
const stars = r => r ? '●'.repeat(Math.round(r))+'○'.repeat(5-Math.round(r))+` <small>${r.toFixed(2)}</small>` : 'new';

/* ── MEDALS ──────────────────────────────────────────────────────────
   beers.json:  "medals":[{"comp":"US Open","level":"gold","year":2026,"show":"wall"}, ...]
   show  "wall" = plaque on the tank + a line on the menu     (GABF, US Open, State Fair, WBC, Brewers Cup)
         "menu" = the menu line only                          (an older medal for the same beer)
         "site" = the record for the website / sell sheet     (points-based comps like DIBC - never the wall)
   The wall carries ONE plaque per tank: the best "wall" medal, for the season it was
   won plus two more (a 2026 medal shows through 2028), then it drops to the menu by
   itself. A plaque only ever hangs on a tank that is pouring. Old shape (medal/medalText)
   still reads, so a cached list from before this change renders the same. */
const MEDAL_RANK={gold:3,silver:2,bronze:1};
function medalsOf(b){
  if(Array.isArray(b.medals)) return b.medals.filter(m=>m&&m.level);
  if(b.medal){ const c=String(b.medalText||'').replace(/\s*(gold|silver|bronze)\s*/i,' ').trim(); return [{comp:c,level:String(b.medal).toLowerCase(),year:b.medalYear||null,show:'wall'}]; }
  return [];
}
function denverYear(){ try{ return parseInt(new Intl.DateTimeFormat('en-US',{timeZone:'America/Denver',year:'numeric'}).format(new Date()),10); }catch(e){ return new Date().getFullYear(); } }
function wallMedal(b){
  const y=denverYear();
  const ms=medalsOf(b).filter(m=>(m.show||'wall')==='wall' && (!m.year || y-m.year<=2));
  ms.sort((a,c)=>(MEDAL_RANK[c.level]||0)-(MEDAL_RANK[a.level]||0) || (c.year||0)-(a.year||0));
  return ms[0]||null;
}
const daysAgo = ts => { if(!ts) return ''; const d=Math.floor((Date.now()-ts)/86400000); if(d===0) return 'fresh · tapped today'; return d<=10?`fresh · tapped ${d}d ago`:''; };

function render(s){
  const _p=new Intl.DateTimeFormat('en-US',{timeZone:'America/Denver',weekday:'short',hour:'numeric',minute:'2-digit'}).formatToParts(new Date()).reduce((o,x)=>(o[x.type]=x.value,o),{}); $('clock').textContent=_p.weekday.toUpperCase()+' · '+_p.hour+':'+_p.minute+' '+(_p.dayPeriod||'').toLowerCase();
  const curtain=window.__noData ? 'offline' : (s.context&&s.context.curtain);
  const cv=$('curtain');
  if(curtain){
    cv.classList.add('on'); cv.classList.toggle('night',curtain==='goodnight');
    if(!$('cRanger').src){$('cRanger').src=document.querySelector('.ranger img').src;$('cWm').src=document.querySelector('.brand img').src;}
    $('cLine').textContent=curtain==='goodnight'?"That's last call":curtain==='offline'?'Back in a moment':curtain==='closed'?'Closed today':'Doors at 11';
    $('cSub').textContent=curtain==='goodnight'?'See you tomorrow · open 11am':curtain==='offline'?'the tap list is reconnecting · ask the bar':curtain==='closed'?'back tomorrow at 11':'Gates breakfast next door til 11';
  } else cv.classList.remove('on');
  const wxWord={default:'SUNNY',hot:'HOT',snow:'SNOW',rain:'RAIN',cold:'COLD'};
  if (s.weather){
    // Dec 18 2026: with the live weather layer on and no answer from the weather service yet, the default scene said
    // SUNNY with no temperature beside it - at any hour, in any weather. No answer, no word.
    $('wxIco').textContent=(s.weather.scene==='default'&&window.__wxWord)?(window.__wx?window.__wxWord(window.__wx.code):(s.weather.label?'SUNNY':'')):(wxWord[s.weather.scene]||'SUNNY'); $('wxDeg').textContent=s.weather.label;
    const ev=s.context&&s.context.event, phase=s.context&&s.context.eventPhase;
    let cls='';
    if (s.weather.scene && s.weather.scene!=='default') cls='scene-'+s.weather.scene;
    if (ev&&ev.title==='Industry night' && phase==='run') cls='scene-industry';
    if (ev&&ev.fest && phase==='run') cls+=' scene-fest';
    document.body.className=cls;
    // NIGHT was the look of the simulated industry-night scene. On the live wall Industry Night runs all day Monday,
    // so every redraw wrote NIGHT beside the temperature until the 5-second tick put the weather back - and with no
    // answer from the weather service it stayed (Dec 21 2026, a Monday, 11:39am). Only the simulation says it now.
    if(cls.includes('scene-industry') && !window.__wxWord) $('wxIco').textContent='NIGHT';
    snow(s.weather.scene==='snow');
  }
  const hh=s.context&&s.context.happyHour;
  $('hhChip').style.display=hh?'flex':'none';
  if(hh) $('hhChip').innerHTML=`HAPPY HOUR <span class="sub">${hh.minutesLeft} MIN LEFT</span>`;
  const k=s.context&&s.context.kitchen;
  $('kChip').style.display=k?'flex':'none';
  if(k) $('kChip').innerHTML=`KITCHEN <span class="sub">CLOSES IN ${k.minutesLeft} MIN</span>`;

  const ev=s.context&&s.context.event, phase=s.context&&s.context.eventPhase, b=$('banner');
  b.classList.remove('gold');
  if(ev && phase==='run'){ b.innerHTML=`<strong>${ev.title}</strong> ${ev.banner}`; b.classList.add('show');document.body.classList.add('bn'); if(ev.wingCounter) b.classList.add('gold'); }
  else if(ev && phase==='promote'){ b.innerHTML=`<strong>Tonight</strong> ${ev.promo}`; b.classList.add('show');document.body.classList.add('bn'); }
  else if(s.weather&&s.weather.banner){ b.innerHTML=`<strong>${wxWord[s.weather.scene]||''} DAY</strong> ${s.weather.banner}`; b.classList.add('show'); }
  else b.classList.remove('show');
  document.body.classList.toggle('bn', b.classList.contains('show'));   // the floor breathes in whenever a banner is up (events, snow day, heat)

  $('wingCell').style.display=(ev&&ev.wingCounter&&phase==='run')?'flex':'none';
  $('wings').textContent=(s.wingsToday||0).toLocaleString();
  if(s.mostPoured){$('most').textContent=`${s.mostPoured.name} · ${s.mostPoured.pouredTodayPints} pt`;}else if(window.__LIVE){$('most').textContent='—';}
  const _mk=$('mostK'); if(_mk) _mk.textContent=window.__LIVE?'Most poured today':'To go';

  const floor=$('floor');
  (function(){
    const n=s.beers.length;
    // Dec 1 2026: the card (6-card.js) hangs in the cell the tanks leave empty. An even count leaves none, so while a
    // card is up the floor gets one more column and the card takes the pair of cells at the end of the second row.
    const pair = n>6 && !!window.__cardSpan && window.__cardSpan(n)===2;
    const cols = n<=6 ? Math.max(n,1) : Math.ceil(n/2) + (pair?1:0);
    floor.style.gridTemplateColumns='repeat('+cols+','+(n>=15?'minmax(0,1fr)':'1fr')+')';
    floor.classList.toggle('dense', n>=15);
    floor.classList.toggle('single',n<=6);
    floor.classList.toggle('across6', n>6 && cols>=6);      // six or more across: the type sizes in 3-fit.css go by this (it used to be "an 11th tank")
    // prune tanks for beers no longer in the feed
    const ids=new Set(s.beers.map(b=>'u-'+b.id));
    [...floor.querySelectorAll('.unit')].forEach(u=>{ if(!ids.has(u.id)) u.remove(); });
  })();
  for(const beer of s.beers){ try{
    let u=document.getElementById('u-'+beer.id);
    if(!u){
      u=document.createElement('div'); u.id='u-'+beer.id;
      u.innerHTML=`
        <div class="tankwrap"><span class="spotcap"></span><div class="sun"></div><div class="vessel">
          <div class="dish"></div>
          <div class="tbody">
            <span class="size"></span><span class="blip">−1</span>
            <span class="nitrotag">Nitro</span><span class="abvchip"></span><span class="lowtag">Running low</span>
            <span class="newtag">Just tapped</span>
            <div class="kicktag"><span>Tank empty</span></div>
            <div class="liquid"><svg class="wave" viewBox="0 0 200 12" preserveAspectRatio="none"><path d="M0 6 Q12.5 0 25 6 T50 6 T75 6 T100 6 T125 6 T150 6 T175 6 T200 6 V12 H0 Z"/></svg><div class="foam"></div><span class="bub" style="left:22%;top:74px;--rise:-66px;width:4px;height:4px;animation-duration:4.6s"></span><span class="bub" style="left:52%;top:96px;--rise:-88px;width:3px;height:3px;animation-duration:6s;animation-delay:1.2s"></span><span class="bub" style="left:76%;top:58px;--rise:-50px;width:5px;height:5px;animation-duration:5.2s;animation-delay:2.3s"></span></div>
            <div class="sheen"></div><div class="weld" style="top:33%"></div><div class="weld" style="top:66%"></div><div class="manway"></div>
          </div>
          <div class="cone"></div><div class="valve"></div>
        </div></div>
        <div class="plate">
          <div class="name"></div><div class="note"></div><div class="taste"></div><div class="meta"></div><div class="adj"></div>
          <div class="row2"><span class="price"></span></div>
          <div class="age"></div>
        </div>`;
      floor.appendChild(u);
      u.querySelector('.wave').style.animationDelay = (-Math.random()*8).toFixed(2)+'s'; if(beer.nitro||/\bnitro\b/i.test(beer.style||'')){ var nliq=u.querySelector('.liquid'); for(var q=0;q<22;q++){ var sp=document.createElement('span'); sp.className='bub n'+(1+q%3); var wall=q%2?3+Math.random()*7:90+Math.random()*7; sp.style.left=wall.toFixed(1)+'%'; sp.style.top=(6+Math.random()*20).toFixed(0)+'px'; sp.style.setProperty('--fall',(70+Math.random()*60).toFixed(0)+'px'); sp.style.animationDelay=(-Math.random()*4).toFixed(2)+'s'; nliq.appendChild(sp);} }
      u.querySelectorAll('.bub').forEach(bb=>{
        bb.style.left=(12+Math.random()*72).toFixed(0)+'%';
        const t=40+Math.random()*70; bb.style.top=t+'px'; bb.style.setProperty('--rise',(-(t-8))+'px');
        bb.style.animationDuration=(3.8+Math.random()*3).toFixed(2)+'s';
        bb.style.animationDelay=(-Math.random()*6).toFixed(2)+'s';
      });
    }
    // NEW for the first week after a beer is added. newSince is beers.json's own tappedAt (Computa stamps it on a new
    // beer), kept at load. Until Nov 20 2026 the loader overwrote that stamp and the map below blanked it, so the tag never showed.
    const tappedMs = typeof beer.newSince==='string' ? Date.parse(beer.newSince) : beer.newSince;
    const fresh = tappedMs && (Date.now()-tappedMs) < 7*86400000;
    const wm = wallMedal(beer);
    u.className='unit'+(beer.tall?' tall':'')+(beer.featured?' featured spotlight':'')+(beer.low&&!fresh?' low':'')+(beer.kicked?' kicked':'')+(wm?' gold':'')+(fresh&&!beer.kicked?' justtapped':'')+(beer.pick?' pick':'')+(beer.sash?' hasSash':'')+(beer.sash==='last keg'?' lastkeg':'')+((beer.nitro||/\bnitro\b/i.test(beer.style||''))?' nitro':'');
    u.querySelector('.newtag').textContent=beer.pick?'Brewers\u2019 pick':'New';
    u.querySelector('.spotcap').textContent=beer.sash||'';
    var smallV=(beer.vessel==='keg-half'||beer.vessel==='serve6');u.querySelector('.lowtag').textContent = beer.pct<=0.04 ? (smallV?'Last pours':'Almost gone') : (smallV?'Low':'Running low');
    u.querySelector('.size').textContent=beer.vesselLabel;
    { var ac=u.querySelector('.abvchip'); if(ac){ var a=parseFloat(beer.abv); ac.textContent=isNaN(a)?'':(Math.round(a*10)/10)+'%'; ac.style.display=isNaN(a)?'none':''; } }   // Nov 2026: ABV lives on the tank, not the price tag
    const liq=u.querySelector('.liquid');
    const shown=Math.min(1,Math.max(0,beer.pct))*0.94;   // never draw past full: a level bigger than the tank (Oct 20 2026, Chela 15.4 bbl in a 10) shows a full tank, not beer floating above it
    liq.style.transform=`translateY(${(1-shown)*100}%)`;
    liq.style.background=`linear-gradient(${beer.colorTop},${beer.color})`;
    liq.querySelector('.wave').style.fill=beer.colorTop;
    u.querySelector('.name').textContent=beer.name;
    (function(){ // the plaque: competition on line one, medal + year on line two - one per tank, best wall medal only
      var tb=u.querySelector('.tbody');var pl=tb.querySelector('.tplaque');
      if(wm){
        if(!pl){pl=document.createElement('div');pl.className='tplaque';tb.appendChild(pl);}
        pl.className='tplaque'+(wm.level==='silver'?' sv':wm.level==='bronze'?' bz':'');
        var key=String(wm.comp||'').toUpperCase()+'|'+String(wm.level).toUpperCase()+'|'+(wm.year||'');
        if(pl.dataset.key!==key){
          pl.dataset.key=key; pl.textContent='';
          if(wm.comp){ var c=document.createElement('span'); c.textContent=String(wm.comp).toUpperCase(); pl.appendChild(c); }
          var l=document.createElement('b'); l.textContent=String(wm.level).toUpperCase(); pl.appendChild(l);
          if(wm.year){ var yr=document.createElement('i'); yr.textContent=String(wm.year); l.appendChild(document.createTextNode(' ')); l.appendChild(yr); }
        }
      } else if(pl){ pl.remove(); }
    })();
    u.querySelector('.meta').textContent=`${beer.style} · ${beer.abv}%`;
    // Oct 20 2026: what it IS (style) on line one, what it TASTES like (the note) on line two - guests order on flavor
    var styleLine = beer.note ? (beer.style||beer.wall||'') : (beer.wall||beer.style||'');
    var tasteLine = String(beer.note||'').replace(/\s*\*?Sent using\*?.*$/i,'').trim();
    u.querySelector('.note').textContent=styleLine; u.querySelector('.note').classList.toggle('long',styleLine.length>30);
    u.querySelector('.taste').textContent=tasteLine; u.querySelector('.taste').classList.toggle('long',tasteLine.length>30);
    var nlen=String(beer.name||'').length; u.querySelector('.name').classList.toggle('longname', nlen>15 && nlen<=24); u.querySelector('.name').classList.toggle('xlongname', nlen>24);   // 16-24 chars: one smaller line; longer: smaller, may wrap
    u.querySelector('.adj').textContent=(beer.adjuncts&&beer.adjuncts.length)?'contains '+beer.adjuncts.join(' · '):'';
    u.querySelector('.price').innerHTML='<span class="tag">$'+beer.price.toFixed(2).replace(/\.00$/,'')+((beer.pourNote||beer.tenOzOnly)?' <span class="p10">10oz</span>':'')+' <span class="dot">\u00b7</span> <span class="abv">'+beer.abv+'%</span></span>';
    u.querySelector('.age').textContent=daysAgo(beer.tappedAt);
    const was=prev[beer.id];
    if(was!==undefined && beer.remainingOz<was){
      odo += Math.max(1, Math.round((was-beer.remainingOz)/16));
      const bl=u.querySelector('.blip');
      bl.textContent='−'+Math.round((was-beer.remainingOz)/16*10)/10+' pt';
      bl.classList.remove('go'); void bl.offsetWidth; bl.classList.add('go');
    }
    prev[beer.id]=beer.remainingOz;
    }catch(e){ console.error('tank render failed', beer&&beer.id, e); }
  }
  if(window.__also && window.__also.length){ renderAlso(window.__also); }
  if(s.side){
    for(const it of s.side){
      const el=$('s-'+it.id); if(!el) continue;
      const bar=el.querySelector('.s-bar i'); if(bar) bar.style.width=(it.pct*100)+'%';
      el.classList.toggle('low-side', it.pct<=0.15);
    }
    if(!window.__also && s.side.find(x=>x.id==='frozen') && $('sFlavor')) $('sFlavor').innerHTML=s.side.find(x=>x.id==='frozen').flavor;   // demo only: live data owns the frozen line (Oct 20 2026 - this used to overwrite it with the sample flavors)
  }
  // odometer + kick detection
  for(const beer of s.beers){
    if(beer.kicked && prevKick[beer.id]===false) celebrateKick(beer.name);
    prevKick[beer.id]=beer.kicked;
  }
  if(window.__LIVE) $('odo').textContent=odo.toLocaleString(); /* showcase: the audited pace is the only writer */
  $('demoTag').textContent=(window.PREVIEW_MODE?'PREVIEW \u00b7 live data \u00b7 what the wall shows during service':'');
}

let snowTimer=null;
function snow(on){
  if(on&&!snowTimer){snowTimer=setInterval(()=>{const f=document.createElement('span');f.className='flake';f.textContent='❄';f.style.left=Math.random()*1920+'px';f.style.fontSize=(8+Math.random()*10)+'px';f.style.animationDuration=(4+Math.random()*5)+'s';document.body.appendChild(f);setTimeout(()=>f.remove(),9500);},300);}
  if(!on&&snowTimer){clearInterval(snowTimer);snowTimer=null;document.querySelectorAll('.flake').forEach(f=>f.remove());}
}

// LIVE SEED from Square sales Mon Sep 7 → Thu Sep 10, 2026
const CAP={tank20:79360,tank10:39680,serve6:5280,'keg-half':1984};
const SIM={beers:[
 {id:'oktoberfest',name:'Oktoberfest',style:'Märzen',abv:5.4,price10:4.75,price:7.5,rating:3.63,vessel:'tank20',vesselLabel:'20 BBL',tall:true,featured:true,color:'#c77a1e',colorTop:'#e8a53a',remainingOz:67456,tappedAt:Date.now()-86400000*3},
 {id:'plattmosphere',name:'Plattmosphere',style:'Hazy IPA',abv:6.9,price10:5.25,price:8.5,rating:3.82,vessel:'tank20',vesselLabel:'20 BBL',tall:true,medals:[{comp:'State Fair',level:'silver',year:2026,show:'wall'}],color:'#d9a83c',colorTop:'#efc76a',remainingOz:5952,tappedAt:Date.now()-86400000*9},
 {id:'nutorious',name:'Nutorious',style:'Pistachio Cream Ale',abv:6.0,price10:5.0,price:8.5,rating:3.88,vessel:'tank10',vesselLabel:'10 BBL',medals:[{comp:'US Open',level:'gold',year:2026,show:'wall'}],color:'#b7893f',colorTop:'#d4a95c',remainingOz:4999,tappedAt:Date.now()-86400000*18},
 {id:'tropical-snow-dance',name:'Tropical Snow Dance',style:'West Coast IPA',abv:6.9,price10:5.25,price:8.5,rating:3.74,vessel:'tank20',vesselLabel:'20 BBL',tall:true,color:'#d69a2b',colorTop:'#eebd55',remainingOz:19840,tappedAt:Date.now()-86400000*12},
 {id:'platty-lite',name:'Platty Lite',style:'Light Lager',abv:4.0,price10:4.25,price:6.5,rating:3.56,vessel:'tank20',vesselLabel:'20 BBL',tall:true,medals:[{comp:'State Fair',level:'silver',year:2026,show:'wall'}],color:'#e3c25a',colorTop:'#f2dc8a',remainingOz:6745,tappedAt:Date.now()-86400000*6},
 {id:'nadare',name:'Nadare',style:'Japanese Rice Lager',abv:5.2,price10:4.75,price:7.5,rating:3.37,vessel:'tank10',vesselLabel:'10 BBL',color:'#e8d58a',colorTop:'#f5e9b3',remainingOz:32140,tappedAt:Date.now()-86400000*2},
 {id:'astronaut-amber',name:'Astronaut Amber',style:'American Amber',abv:5.3,price10:4.75,price:7.5,rating:3.51,vessel:'tank10',vesselLabel:'10 BBL',color:'#a8542a',colorTop:'#c97648',remainingOz:31347,tappedAt:Date.now()-86400000*15},
 {id:'witbier',name:'Witbier',style:'Witbier / Blanche',abv:4.3,price10:4.75,price:7.5,rating:3.6,vessel:'tank10',vesselLabel:'10 BBL',color:'#e6d9a0',colorTop:'#f3ecc4',remainingOz:1904,tappedAt:Date.now()-86400000*4},
 {id:'chela',name:'Chela Morena',style:'Mexican Dark Lager',abv:4.9,price10:4.5,price:7.0,rating:3.74,vessel:'keg-half',vesselLabel:'1/2 BBL',color:'#6e4a2a',colorTop:'#8a5f38',remainingOz:1091,tappedAt:Date.now()-86400000*6},
 {id:'madagascar-dream',name:'Madagascar Dream',style:'Vanilla Cream · Nitro',abv:6.0,price10:5.0,price:8.0,rating:3.75,vessel:'tank10',vesselLabel:'10 BBL',color:'#c9973c',colorTop:'#e6bd6e',remainingOz:19840,tappedAt:Date.now()-86400000*21},
 {id:'kakou',name:'KĀKOU',style:'Golden Stout · Nitro',abv:5.8,price10:5.25,price:8.5,rating:3.9,vessel:'tank10',vesselLabel:'10 BBL',color:'#dfa93c',colorTop:'#eec468',remainingOz:1267,tappedAt:Date.now()-86400000*8},
]
,poured:{'oktoberfest':16,'platty-lite':16,'plattmosphere':16,'astronaut-amber':16,'chela':10},wings:847,side:[{id:'cider',pct:.62},{id:'seltzer',pct:.34},{id:'frozen',flavor:'Mexican Firing Squad'}]};

/* ── LIVE TAP DATA ───────────────────────────────────────────────────
   What's pouring lives in beers.json, not in this file.

   On boot we load it synchronously so the board renders the real list
   immediately. Every 20s we re-check; if the file changed (and looks the
   same on the next check too), the page reloads. A reload on a wall
   display is invisible and it's bulletproof — no half-rendered tanks.

   If beers.json is missing or the network is down, the list compiled
   into this file below is used instead, so the board never goes blank.

   >> EDIT beers.json TO CHANGE WHAT'S POURING. Never edit this file. */
const FALLBACK_BEERS = SIM.beers.slice();
let _tapFp = null;   // fingerprint of the beers.json we booted with
// One fingerprint of the file's text, used at boot and by the 20-second check. Until Nov 2026 the two were computed
// differently and the check threw before it ever compared them, so it never fired: the wall only picked up tap
// changes because it happened to be reloading every few minutes for another reason (see 3-qol.js).
function tapFingerprint(text){ var h = 5381; for(var i = 0; i < text.length; i++){ h = ((h << 5) + h + text.charCodeAt(i)) | 0; } return text.length + ':' + h; }

(function bootTaps(){
  try{
    const x = new XMLHttpRequest();
    x.open('GET', 'beers.json?t=' + Date.now(), false);   // sync: kiosk boot
    x.send(null);
    if(x.status >= 200 && x.status < 300){
      const d = JSON.parse(x.responseText);
      if(d && Array.isArray(d.beers) && d.beers.length){
        // beers.json stores freshness as plain days; the board wants a timestamp
        d.beers.forEach(function(b){
          b.newSince = (typeof b.tappedAt==='number' || typeof b.tappedAt==='string') ? b.tappedAt : null;   // the day it was added, for the NEW tag
          b.tappedAt = Date.now() - 86400000 * (b.tappedDaysAgo || 0);
        });
        _tapFp     = tapFingerprint(x.responseText);
        SIM.beers  = d.beers; window.__hours = d.hours || window.__hours || {}; window.__mapOverride = d.map || ''; window.__also = Array.isArray(d.also) ? d.also : null; window.__card = d.card || null;
        // remember the last good list so an outage shows something recent,
        // not whatever was compiled into this file months ago
        try{ localStorage.setItem('ppb_taps', x.responseText); }catch(_){}
        console.log('[taps] booted with ' + d.beers.length + ' beers from beers.json');
        return;
      }
    }
    throw new Error('HTTP ' + x.status);
  }catch(e){
    console.warn('[taps] beers.json unavailable:', e.message);
    // 1st fallback: the last list this browser successfully loaded
    try{
      const cached = localStorage.getItem('ppb_taps');
      if(cached){
        const d = JSON.parse(cached);
        if(d && Array.isArray(d.beers) && d.beers.length){
          d.beers.forEach(function(b){ b.newSince = (typeof b.tappedAt==='number' || typeof b.tappedAt==='string') ? b.tappedAt : null; b.tappedAt = Date.now() - 86400000 * (b.tappedDaysAgo || 0); });
          SIM.beers = d.beers; window.__hours = d.hours || window.__hours || {}; window.__mapOverride = d.map || ''; window.__card = d.card || null;
          console.warn('[taps] using last cached list (' + (d.updated || 'no stamp') + ')');
          return;
        }
      }
    }catch(_){}
    // 2nd fallback: nothing trustworthy to show. Curtain up, keep retrying
    // (checkTaps reloads the moment beers.json is reachable). Never a stale list as if live.
    console.warn('[taps] no cache either — curtain until the list is reachable');
    SIM.beers = [];
    window.__noData = true;
  }
})();

/* Also Pouring from data. Computa edits beers.json["also"] ("remove X from also pouring", "X is now Y",
   "add X to also pouring: sub, $9"); the panel rebuilds from it. No "also" key = the markup in board.html.
   Dec 3 2026: a row marked "na": true (the N/A kombucha on the draft line) is not drawn here - the panel's foot
   already says "NA options too", and eight rows is what fits above the ranger. The phone menu lists it under
   N/A & Soft Drinks (tools/menu_build.py) and Computa edits it with "na kombucha is now ...".
   Dec 22 2026: a row marked "out": true is not drawn either. The bar ran out of the seasonal cider, the crew 86'd it
   twice, and the wall kept the row with "ask your bartender" under it. Computa marks a row out when it is 86'd (or
   its last drink is) and clears the mark when it is back; the row keeps its place in the file meanwhile. */
var _alsoFp = '';
function renderAlso(list){
  var side = document.getElementById('side'); if(!side) return;
  list = (list||[]).filter(function(it){ return !(it && (it.na || it.out)); });
  var fp = JSON.stringify(list); if(fp === _alsoFp) return; _alsoFp = fp;
  var esc = function(t){ return String(t==null?'':t).replace(/[&<>"]/g, function(c){ return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]; }); };
  // Nov 2026: ciders always sit together - every cider row moves up to sit right after the first one,
  // whatever order the crew added them in. Everything else keeps its order.
  (function(){ var isC=function(it){ return /cider/i.test(it&&it.name||''); }; var firstC=-1;
    for(var i=0;i<list.length;i++){ if(isC(list[i])){ firstC=i; break; } }
    if(firstC>=0){ var ciders=list.filter(isC), rest=list.filter(function(it){ return !isC(it); });
      list = rest.slice(0, firstC).concat(ciders, rest.slice(firstC)); } })();
  var html = '<div class="side-h">Also pouring</div>', more = 0;
  list.forEach(function(it){
    var sub = esc(it.sub||'').replace(/\s*\u00b7\s*/g, ' &middot; ');
    var frozen = /frozen/i.test(it.name||'');
    if(frozen) sub = sub.replace(/ &middot; /g, '<br>');
    // Dec 1 2026: a category with more under it than its line holds (the four hot cocktails) is a list - one drink to a
    // line, the price up beside the first. Run together they wrapped mid-name, five lines deep, the dots left hanging.
    // The line under a name is about 228px less its price (15px a character) and the type runs about 8.2px a letter.
    // One-word names (red, white, rose) still run together: they wrap cleanly and take less room that way.
    var parts = String(it.sub||'').split('\u00b7').map(function(p){ return p.trim(); }).filter(Boolean);
    var listed = !frozen && parts.length>1 && parts.some(function(p){ return /\s/.test(p); }) &&
                 parts.join(' \u00b7 ').length*8.2 > 228 - 15*String(it.price||'').length;
    if(listed) sub = parts.map(esc).join('<br>');
    if(listed || frozen) more += Math.max(0, parts.length-1);
    var slug = String(it.name||'').toLowerCase().replace(/[^a-z0-9]+/g,'-').replace(/^-|-$/g,'');
    var flavor = '<span class="s-flavor"' + (frozen?' id="sFlavor"':'') + '>' + sub + '</span>', price = '<span class="s-price">' + esc(it.price||'') + '</span>';
    html += '<div class="s-item' + (frozen?' frozen':'') + (listed?' listed':'') + '" id="s-' + slug + '"><span class="s-name">' + esc(it.name) + '</span>' +
            '<div class="s-row">' + (listed ? price + flavor : flavor + price) + '</div></div>';
  });
  html += '<div class="s-foot">Full bar &middot; NA options too</div>';
  side.innerHTML = html;
  // Seven one-line rows are what fits above the ranger at his full size (a row is about 69px, an extra line 22).
  // Past that the rows close up a little (css: .side.tight) before he has to give up any height (7-seat.js).
  side.classList.toggle('tight', list.length*69 + more*22 > 500);
  snugRows();
}

/* Dec 31 2026: the prices went from "$9" to "$9.50", which left less room beside them: "Two Towns Huckleberry" and
   "red, white, rose" each wrapped to a second line, the card grew, and the ranger shrank to 69% to stay out of it.
   When the card is already tight, a row that wraps gets slightly smaller type (css: .snug) - but only where that
   puts it back on one line. Measured again once the fonts are in, since the fallback font is a different width. */
function snugRows(){
  var side = document.getElementById('side'); if(!side) return;
  Array.prototype.forEach.call(side.querySelectorAll('.s-item'), function(it){
    it.classList.remove('snug');
    if(!side.classList.contains('tight') || it.classList.contains('listed') || it.classList.contains('frozen')) return;
    var fl = it.querySelector('.s-flavor'); if(!fl) return;
    var one = parseFloat(getComputedStyle(fl).lineHeight) || 22;
    if(fl.offsetHeight < one*1.5) return;
    it.classList.add('snug');
    if(fl.offsetHeight >= one*1.5) it.classList.remove('snug');
  });
  if(window.__seatRanger) window.__seatRanger();
}
try{ if(document.fonts && document.fonts.ready) document.fonts.ready.then(snugRows); }catch(e){}

let _tapSeen = null;   // a changed file has to look the same on two checks in a row before the wall acts on it
async function checkTaps(){
  try{
    const r = await fetch('beers.json?t=' + Date.now(), {cache:'no-store'});
    if(!r.ok) return;
    const txt = await r.text();
    const d = JSON.parse(txt);
    if(!d || !Array.isArray(d.beers) || !d.beers.length) return;
    const fp = tapFingerprint(txt);
    if(_tapFp && fp !== _tapFp){
      if(fp !== _tapSeen){ _tapSeen = fp; return; }   // first sighting (or a half-published site): confirm in 20s
      console.log('[taps] change detected — reloading');
      reloadSafely('taps changed'); return;
    }
    _tapSeen = null;
    // booted on fallback, file now reachable: adopt it
    if(!_tapFp){ console.log('[taps] beers.json now reachable — reloading'); reloadSafely('taps reachable'); }
  }catch(e){ /* offline: keep showing what we have */ }
}
setInterval(checkTaps, 20000);

// Every reload goes through __safeReload (3-qol.js): it fetches the page first and only reloads if that worked,
// so the wall is never reloaded into a network outage (which leaves the TV on the browser's "no internet" page).
function reloadSafely(why){ if(window.__safeReload) window.__safeReload(why); else location.reload(); }

// Daily refresh while closed. It keeps asking through the 3 o'clock hour until one reload succeeds, so a
// network blip at 3:00 exactly doesn't cost the wall its fresh start for the day.
const _bootAt = Date.now();
setInterval(function(){ var n=new Date();
  if(n.getHours()===3 && Date.now()-_bootAt > 3600000) reloadSafely('3am refresh');
}, 60000);


window.__scene='default';
const NEXT={id:'fresh-hop-pale',name:'Fresh Hop Pale',style:'Wet Hop Pale Ale',abv:5.5,price:8.0,rating:0,vessel:'tank10',vesselLabel:'10 BBL',color:'#b8cf5e',colorTop:'#d4e88a',remainingOz:39680,tappedAt:Date.now()};
function payload(){
  const scenes={
    default:{weather:{scene:'default',icon:'☀️',label:'78°'},context:{}},
    hot:{weather:{scene:'hot',icon:'🔥',label:'94°',banner:'Scorcher. Lagers and the slushie machine up top.'},context:{}},
    snow:{weather:{scene:'snow',icon:'❄️',label:'28°',banner:'Snow day. Nitro pours lead the board.'},context:{}},
    industry:{weather:{scene:'default',icon:'🌙',label:'66°'},context:{event:{title:'Industry night',banner:'Show your paystub or POS login · specials til close'},eventPhase:'run'}},
    trivia:{weather:{scene:'default',icon:'☀️',label:'71°'},context:{event:{title:'Trivia Tuesday',promo:'Trivia tonight · 7pm · free to play · winners drink cheaper'},eventPhase:'promote'}},
    wings:{weather:{scene:'default',icon:'☀️',label:'74°'},context:{event:{title:'Wing Wednesday',banner:'Dozen wings $12 · Full nachos $12 · Personal pitchers: Platty Lite $10, any beer $12',wingCounter:true},eventPhase:'run'}},
    hh:{weather:{scene:'default',icon:'☀️',label:'78°'},context:{happyHour:{minutesLeft:47},kitchen:{minutesLeft:18}}},
    fest:{weather:{scene:'default',icon:'☀️',label:'76°'},context:{event:{title:'Oktoberfest',banner:'South Pearl Oktoberfest today · Festbier + steins pouring til 10 · real bathrooms, no lines',fest:true,wingCounter:false},eventPhase:'run'}},
    preopen:{weather:{scene:'default',icon:'☀️',label:'64°'},context:{curtain:'preopen'}},
    goodnight:{weather:{scene:'default',icon:'🌙',label:'58°'},context:{curtain:'goodnight'}}
  };
  const sc=scenes[window.__scene]||scenes.default;
  const beers=SIM.beers.map(b=>{const cap=CAP[b.vessel];
    if(!window.__LIVE){
      /* HONEST SHOWCASE: no server = no invented state. Healthy neutral fills, no fake stats. */
      let h=0; for(const c of b.id) h=(h*31+c.charCodeAt(0))>>>0;
      const fill=0.32+((((h*2654435761)>>>0)%63)/100);
      /* hash sets the opening level; once materialized, showcase pours draw it down for real */
      const oz=(typeof b.remainingOz==='number'&&!isNaN(b.remainingOz))?b.remainingOz:cap*fill;
      return{...b,capacityOz:cap,remainingOz:oz,pct:oz/cap,pintsLeft:Math.floor(oz/16),
        low:(oz/cap)<=0.10,kicked:false,tappedAt:null,pouredTodayPints:0};
    }
    return{...b,capacityOz:cap,pct:b.remainingOz/cap,pintsLeft:Math.floor(b.remainingOz/16),low:b.remainingOz>0&&b.remainingOz/cap<=0.05,kicked:b.remainingOz<=0,pouredTodayPints:Math.round((SIM.poured[b.id]||0)/16)}});
  /* Oct 20 2026: the wall reads light to dark, left to right, top row first - by each beer's own liquid colour,
     so a new beer slots itself in. Ties (same colour) fall back to the bigger tank first. */
  const lum = c => { const h=String(c||'').replace('#',''); if(h.length<6) return 0.5;
    const [r,g,b]=[0,2,4].map(i=>parseInt(h.substr(i,2),16)/255); return 0.2126*r+0.7152*g+0.0722*b; };
  beers.sort((x,y)=> (lum(y.color)-lum(x.color)) || (y.capacityOz-x.capacityOz));
  let most=null,mx=0;for(const b of beers)if(b.pouredTodayPints>mx){mx=b.pouredTodayPints;most=b}
  return{beers,side:SIM.side,wingsToday:SIM.wings,mostPoured:most,weather:sc.weather,context:sc.context,mode:'demo'};
}


function simulate(){ /* showcase heartbeat: one sim pint at a time - ONLY when there is no beers.json (demo/preview) */
  if(window.__LIVE || (typeof _tapFp!=='undefined' && _tapFp)) return;   /* Oct 13 2026: with real beers.json levels this used to pin twelve tanks to a Sept 8 table and fake-pour them, so nothing anyone typed ever showed on the wall */
  // materialize each tank's volume once, so pours subtract from real numbers
  const REAL_LEVELS={"oktoberfest": 0.85, "plattmosphere": 0.12, "tropical-snow-dance": 0.261, "platty-lite": 0.96, "nutorious": 0.96, "nadare": 0.826, "astronaut-amber": 0.823, "madagascar-dream": 0.5, "kakou": 0.16, "watermelon-sour": 0.05, "pacific-detour": 0.6, "witbier": 0.64}; // Greg's Mon 9/8 inventory − his burn rates × 3.6 days (Square: this week ran 1.00× normal) + Jules's Wed notes
  try{ const snap=payload(); snap.beers.forEach(pb=>{ const sb=SIM.beers.find(x=>x.id===pb.id); if(!sb) return;
    if(REAL_LEVELS[pb.id]!==undefined) sb.remainingOz=Math.round(REAL_LEVELS[pb.id]*pb.capacityOz);
    else if(sb.remainingOz==null||isNaN(sb.remainingOz)) sb.remainingOz=pb.remainingOz; }); }catch(e){}
  const popular=['oktoberfest','plattmosphere','platty-lite','tropical-snow-dance','oktoberfest','nutorious','chela','astronaut-amber','oktoberfest','kakou','madagascar-dream','nadare','chela'];
  function pour(){
    const id=popular[Math.floor(Math.random()*popular.length)];
    const beer=SIM.beers.find(b=>b.id===id);
    if(beer && beer.remainingOz>320){ beer.remainingOz-=(Math.random()<0.25?10:16); try{render(payload());}catch(e){} }
    setTimeout(pour, 25000+Math.random()*20000);
  }
  setTimeout(pour, 6000);
}
simulate();
try{render(payload());}catch(e){document.body.innerHTML='<div style="font-family:sans-serif;color:#293d22;background:#e7eacd;padding:40px;font-size:28px">Board error: '+e.message+'<br><br>This TV browser may be too old — try a Fire Stick / Chromecast with Chrome.</div>';throw e;}
(function pourLoop(){ setTimeout(function(){ simulate(); pourLoop(); }, 90000+Math.random()*180000); })();
/* spotlight walker retired — featured rotation drives sash+glow+sun as one */
setTimeout(()=>{const units=[...document.querySelectorAll('.unit')];if(units.length){spotIx=0;units[0].classList.add('spotlight');}},4000);
/* dusk is set by shade() in 3-qol.js from the real sunset (golden hour), not from a fixed 5pm */
