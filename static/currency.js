"use strict";

function quoteLabel(q) {
  if(!q) return "";
  const source={live:"Hämtad kurs",lokal:"Lokal kurs",reserv:"Reservkurs"}[q.source]||"Kurs";
  const rate=(q.rate_micro/1e6).toLocaleString("sv-SE",{maximumFractionDigits:6});
  return fmtIn(q.amount)+" "+q.currency+" = "+fmt(q.sek??Math.round(q.amount*q.rate_micro/1e6))+
    " · "+source+" "+rate+(q.date?" · "+q.date:"");
}

// Slå bara upp ett komplett valutabelopp. Fördröjda svar får aldrig ersätta ny inmatning.
function currencyInput(input, saved=null) {
  input.inputMode="text";
  input.title="Skriv kronor eller exempelvis 15 EUR, 20 USD eller 9,50 GBP";
  const info=h("div",{class:"currency-note","aria-live":"polite"},quoteLabel(saved));
  let timer, pending, last, original=input.value;
  const parse=()=>{
    const match=input.value.trim().match(/^(.+?)\s*(EUR|USD|GBP)$/i);
    if(!match) return null;
    const amount=parseKr(match[1]);
    if(!amount || amount<0) throw new Error("Ange ett positivt valutabelopp.");
    return {amount,currency:match[2].toUpperCase()};
  };
  async function get() {
    clearTimeout(timer);
    const raw=input.value;
    const data=parse();
    if(!data) return null;
    if(!pending || last!==raw){
      last=raw;
      info.textContent="Hämtar kurs…";
      pending=api("POST","/api/fx/quote",data,{quiet:true});
    }
    const job=pending;
    try {
      const q=await job;
      if(job!==pending || input.value!==raw) throw new Error("Beloppet har ändrats.");
      info.textContent=quoteLabel(q)+(q.warning?" · "+q.warning:"");
      info.classList.toggle("neg",!!q.warning);
      return q;
    } catch(e) {
      if(job===pending){ info.textContent=e.message; pending=null; }
      throw e;
    }
  }
  input.addEventListener("input",()=>{
    clearTimeout(timer); pending=null;
    info.classList.remove("neg");
    info.textContent=input.value===original?quoteLabel(saved):"";
    if(/(eur|usd|gbp)\s*$/i.test(input.value)) timer=setTimeout(()=>get().catch(e=>{if(!pending)info.textContent=e.message;}),350);
  });
  input.quote=async()=>{
    const raw=input.value;
    const q=await get();
    if(q?.warning && !(await confirmDialog("Kontrollera kursen",quoteLabel(q)+" · "+q.warning,"Använd kursen"))) return false;
    if(raw!==input.value || !input.isConnected) return false;
    return q;
  };
  input.showQuote=q=>{
    saved=q;
    original=input.value;
    info.textContent=quoteLabel(q);
  };
  return info;
}

async function saveConverted(input,it,key) {
  try {
    const q=await input.quote();
    if(!q) {input.value=fmtIn(it[key]); input.showQuote(it[key+"_fx"]); return;}
    const raw=input.value;
    if(await saveItem(it,{[key]:q.sek,[key+"_fx"]:q})){
      if(input.value!==raw)return;
      input.value=fmtIn(q.sek);
      input.dataset.orig=input.value;
      input.showQuote(q);
    } else if(input.value===raw) {
      input.value=fmtIn(it[key]);
      input.showQuote(it[key+"_fx"]);
    }
  } catch(e){ toast(e.message,true); }
}

async function convertedPrice(input,currency) {
  const q=await input.quote();
  if(q===false) return null;
  if(q) return {amount:q.sek,currency:"SEK"};
  return {amount:readAmount(input,{allowEmpty:false}),currency:currency.value};
}
