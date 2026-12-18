/* THE CARD (Nov 18 2026): one plain card in the tank space the wall isn't using.
   An odd number of beers leaves one cell of the grid empty - 11 beers, 12 spaces. That space can carry the one
   thing the house wants a guest to know this month (gift cards in December, the mug club, NYE tickets).

   It is data, not code. beers.json:
     "card": { "title": "Gift cards",
               "lines": ["Buy $50, get a $10 bonus card", "Buy $100, get a $25 bonus card"],
               "foot":  "Through Dec 24 · bonus cards good Jan 2 – Mar 31",
               "wire":  "gift cards · buy $50, get a $10 bonus card · buy $100, get $25 · through Dec 24",
               "from": "2026-11-27", "until": "2026-12-24" }
   No card in the file, outside its dates, or the doors closed = nothing is drawn. The ticker line follows the same
   dates and needs no free space. Dates are Denver days, inclusive. Amounts ($50) are set in the price face automatically.

   Dec 1 2026 - it has a place at every count from 7 to 13. It used to hang only when the count was odd, so the gift
   card sign came off the wall on Nov 29 when a beer was 86'd and eleven taps became ten. Now an even count (8, 10, 12)
   gets one more column while a card is up, and the card takes the two cells that leaves at the end of the second row -
   wider, type a size up. Ten taps with a card are laid out six across, the way eleven are. 0-app.js asks __cardSpan
   how many cells the card wants before it sets the columns. Not at 6 or fewer (one row of big tanks) or at 14 and
   up (the tanks are already as small as they go); the ticker carries it there. */
(function(){
  function today(){
    try{ return new Intl.DateTimeFormat('en-CA',{timeZone:'America/Denver',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date()); }
    catch(e){ return new Date().toISOString().slice(0,10); }
  }
  function live(){
    var c=window.__card;
    if(!c || typeof c!=='object' || !c.title) return null;
    var d=today();
    if(c.from && d<String(c.from)) return null;
    if(c.until && d>String(c.until)) return null;
    return c;
  }
  window.__cardLive=live;
  // cells the card takes at this count: 1 = the cell an odd count leaves over, 2 = the pair one more column makes on an even count, 0 = no card
  function span(n){
    if(!live()) return 0;
    if(n>=7 && n<=13 && n%2===1) return 1;
    if(n>=8 && n<=12 && n%2===0) return 2;
    return 0;
  }
  window.__cardSpan=span;
  function esc(s){ return String(s==null?'':s).replace(/[&<>"']/g,function(ch){ return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]; }); }
  function money(s,tag){ return esc(s).replace(/\$\d+(?:\.\d\d)?/g,'<'+tag+'>$&</'+tag+'>'); }

  function place(s){
    var floor=document.getElementById('floor'); if(!floor) return;
    var el=document.getElementById('promoCard');
    var c=live(), n=((s&&s.beers)||[]).length;
    var cells=span(n);
    if(!c || !cells || document.body.classList.contains('curtained')){ if(el) el.remove(); return; }
    var html='<div class="promo-h">'+esc(c.title)+'</div>'
      +(Array.isArray(c.lines)?c.lines:[]).slice(0,3).map(function(l){ return '<div class="promo-l">'+money(l,'b')+'</div>'; }).join('')
      +(c.foot?'<div class="promo-f">'+String(c.foot).split(/\s+\u00b7\s+/).map(function(f){ return '<span>'+esc(f)+'</span>'; }).join('<i> \u00b7 </i>')+'</div>':'');   // each fact its own span: the wide card gives them a line apiece
    if(!el){ el=document.createElement('div'); el.id='promoCard'; }
    el.className='promo'+(cells===2?' wide':'')+(n>=12?' tight':'');      // seven across from twelve up (twelve with a card, thirteen without)
    if(el.__html!==html){ el.innerHTML=html; el.__html=html; }
    if(floor.lastElementChild!==el) floor.appendChild(el);   // always the last cell, whatever order the tanks arrived in
  }
  function wire(){
    var c=live(), line=(c&&c.wire)?money(c.wire,'em'):'';
    if(line!==(window.__cardWire||'')){ window.__cardWire=line; if(window.__buildWire) window.__buildWire(); }
  }
  var _r=render;
  render=function(s){ var out=_r(s); try{ place(s); wire(); }catch(e){ console.warn('[card]',e); } return out; };
  // Dec 18 2026: the card is hung by render(), and the last render of boot runs before this file has wrapped it. What
  // hung the card was the render after that - the one the weather answer sets off a moment later. With no answer from
  // the weather service when the page loaded there was no card and no ticker line until the next reload, or the next
  // hourly try. Draw once here, so the card depends on nothing but its own dates.
  try{ if(typeof payload==='function') render(payload()); }catch(e){ console.warn('[card]',e); }
})();
