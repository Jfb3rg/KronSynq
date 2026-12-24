"use strict";

function allocationControl(d,purpose,title) {
  const accounts=d.accounts.filter(a=>a.kind==="reserve" && a.purpose===purpose);
  const rows=d.items.filter(i=>i.kind==="reserve_alloc" && accounts.some(a=>a.id===i.account_id));
  if(!accounts.length) return h("a",{href:"#/konton"},"Lägg till reserv");
  if(rows.length>1 || accounts.length>1) return h("button",{class:"btn",onclick:()=>{
    dialog(title,h("div",null,rows.map(i=>h("button",{class:"btn",onclick:e=>{
      e.target.closest("dialog").remove();itemDialog(d,i);
    }},i.label+" · "+fmt(i.eff))),h("a",{href:"#/konton",onclick:e=>e.target.closest("dialog").remove()},"Konton och reserver")));
  }},fmt(d.summary.allocs[purpose])+" · Fördela");
  const a=accounts[0], row=rows[0];
  const input=amountInput(row?.budget??0,{"aria-label":title,"data-fk":purpose});
  if(a.simple_transport) input.title="Ange 0 om bränslet redan ingår i en räkning.";
  input.addEventListener("keydown",e=>{
    if(e.key==="Escape") input.value=fmtIn(row?.budget??0);
    if(e.key==="Enter") input.blur();
  });
  input.addEventListener("change",async()=>{
    try {
      const amount=readAmount(input,{allowEmpty:false});
      if(amount===row?.budget) return;
      if(amount<0) throw new Error("Avsättningen får inte vara negativ.");
      input.disabled=true;
      const r=await api("POST","/api/month/"+d.year+"/"+d.month+"/allocation",
        {amount,account_id:a.id,item_id:row?.id,before:row?.budget,actual:row?.actual,revision:row?.revision});
      if(d.year===ST.year && d.month===ST.month && location.hash.startsWith("#/manad")){
        const open=$("#m-sum details")?.open;
        const focus=document.activeElement?.dataset.fk;
        renderMonth(r);
        if(open && $("#m-sum details")) $("#m-sum details").open=true;
        if(focus) document.querySelector('[data-fk="'+CSS.escape(focus)+'"]')?.focus();
        toast(row?.actual!=null?"Budget sparad. Utfallet styr summan.":"Avsättning sparad");
      }
    } catch(e) {
      input.value=fmtIn(row?.budget??0);
      if(!e.status) toast(e.message,true);
    } finally { input.disabled=false; }
  });
  const details = a.simple_transport && row ? h("button",{
    class:"btn ghost", "aria-label":"Detaljer för Transport", onclick:()=>itemDialog(d,row)
  },"⋯") : null;
  return h("div",null,details?h("div",{class:"transport-input"},input,details):input,
    row?.actual!=null?h("small",null,"Utfall styr · "+fmt(row.actual)):null);
}

function reservePanel(d) {
  const accounts=d.accounts.filter(a=>a.kind==="reserve" && a.overview);
  const tax=accounts.find(a=>a.purpose==="tax");
  return h("div",{class:"reserves"},
    tax?d.items.filter(i=>i.lens_candidate).map(i=>h("div",{class:"info"},
      i.label+" · "+fmt(i.eff)+" är importerad som räkning. ",
      h("button",{class:"btn",onclick:async()=>{
        if(await confirmDialog("Betala från sparkontot?","Flytta den här betalningen till "+tax.name+". Den räknas då inte igen bland räkningarna. Belopp och betalstatus behålls.","Flytta")){
          renderMonth(await itemRequest(i,"PATCH",{kind:"reserve_payment",account_id:tax.id,payment_class:"lenses",recurring:false}));
        }
      }},"Betala från sparkontot"))):null,
    accounts.map(a=>{
      const o=a.overview, c=o.current;
      const next=o.plan.find(r=>r.paid>0);
      const short=o.plan.find(r=>r.closing!==null && r.closing<0);
      const detail=h("details",{class:"reserve-card"},
        h("summary",null,h("strong",null,a.name),h("span",null,"Budget "+fmt(c.added??0)),
          a.budget_only?null:h("span",null,c.actual_closing==null?"Saldo ej angivet":"Saldo "+fmt(c.actual_closing))),
        h("p",null,a.separate?"Separat sparkonto. Överföringar går från lönekontot. Betalningar dras direkt härifrån.":"Öronmärkt på lönekontot. Avsättningen är en budgetpost."),
        h("p",{class:"small muted"},"Budgeten här visar samma avsättning som i månadens lista."),
        h("p",null,"Planerat vid månadens slut "+fmt(c.closing)+" · Avsatt "+fmt(c.added??0)+" · Betalningar "+fmt(c.paid??0)),
        a.budget_only?null:h("p",null,"Bokfört · Ingående "+fmt(c.actual_opening)+" + "+fmt(c.actual_in??0)+" − "+fmt(c.actual_out??0)+" = "+fmt(c.before_check),
          c.check!=null?" · Avstämt slutsaldo "+fmt(c.check):""),
        h("div",{class:"row"},
          d.items.filter(i=>i.kind==="reserve_alloc" && i.account_id===a.id).map(i=>
            h("button",{class:"btn",onclick:()=>itemDialog(d,i)},"Ändra avsättning · "+i.label)),
          !d.items.some(i=>i.kind==="reserve_alloc" && i.account_id===a.id)?
            h("button",{class:"btn",onclick:()=>itemDialog(d,null,"reserve_alloc",a.id)},"Lägg till avsättning"):null,
          h("button",{class:"btn",onclick:()=>openingDialog(a,d)},"Ange ingångssaldo"),
          h("button",{class:"btn",onclick:()=>reconcile(d,a)},"Stäm av saldo"),
          h("button",{class:"btn",onclick:()=>accountDialog(a)},"Ändra konto"),
          h("button",{class:"btn",onclick:()=>itemDialog(d,null,"reserve_payment",a.id)},"Ny betalning")),
        h("h3",null,"Kommande tolv månader"),
        h("p",null,next?"Nästa planerade betalning · "+period([next.year,next.month])+" · "+fmt(next.paid):"Inga kommande betalningar registrerade."),
        short?h("p",{class:"neg"},"Beräknat underskott i "+period([short.year,short.month])+" · "+fmt(short.closing)):null,
        o.annual?h("p",null,(a.annual_cost!=null?"Angiven årskostnad ":"Registrerade betalningar under kommande tolv månader ")+fmt(o.annual)+
          " · Förslag per månad "+fmt(o.monthly)+" · Årsmarginal med nuvarande återkommande avsättning "+fmt(o.margin)):
          h("p",null,"Ange årskostnad under Ändra konto för att få ett sparförslag."),
        h("p",{class:"muted small"},"* Saknad månad utgår från senaste budgetens återkommande avsättning. Prognosen tar bara med registrerade betalningar. Sparförslag = årskostnad delat med 12."),
        h("div",{class:"tablewrap"},h("table",null,
          h("thead",null,h("tr",null,["Månad","Avsättning","Betalning","Saldo"].map(x=>h("th",null,x)))),
          h("tbody",null,o.plan.map(r=>h("tr",null,h("td",null,period([r.year,r.month])+(r.estimate?"*":"")),
            ...[r.added,r.paid,r.closing].map(v=>h("td",{class:"r"},fmt(v)))))))));
      return detail;
    }));
}

function reconcile(d,a) {
  const r=a.overview.current;
  const amount=amountInput(r.check??r.before_check);
  dialog("Stäm av "+a.name,h("div",null,
    h("p",null,"Ange kontots saldo vid slutet av "+period([d.year,d.month])+". Det blir ingående saldo nästa månad. Tidigare månader påverkas inte. Töm fältet för att ta bort avstämningen."),
    field("Avstämt slutsaldo",amount)),[{label:"Avbryt"},{label:"Spara",cls:"primary",onClick:async()=>{
      renderMonth(await api("POST","/api/accounts/"+a.id+"/check",{year:d.year,month:d.month,balance:readAmount(amount),before:r.check??null}));
    }}]);
}
