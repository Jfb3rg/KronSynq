"use strict";

function allocationControl(d,purpose,title) {
  const accounts=d.accounts.filter(a=>a.kind==="reserve" && a.purpose===purpose &&
    (!a.archived || d.items.some(i=>i.kind==="reserve_alloc" && i.account_id===a.id)));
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
      const r=await queueEdit(()=>api("POST","/api/month/"+d.year+"/"+d.month+"/allocation",
        {amount,account_id:a.id,item_id:row?.id,before:row?.budget,actual:row?.actual,revision:row?.revision}));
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
  const tax=accounts.find(a=>!a.archived && a.purpose==="tax");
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
      const short=o.plan.find(r=>r.month>=d.month && r.closing!=null && r.closing<0);
      const optional=d.summary.warnings.find(w=>w.account_id===a.id && !w.acked && w.type==="reserve_unknown");
      const detail=h("details",{class:"reserve-card","data-account":a.id},
        h("summary",null,h("strong",null,a.name,a.archived?" (arkiverat)":""),h("span",null,"Avsättning "+fmt(c.added)),
          a.budget_only?null:h("span",{class:c.actual_closing==null?"balance-optional":null},c.actual_closing==null?"Saldo ej angivet":"Bokfört saldo "+fmt(c.actual_closing))),
        optional?renderWarning(d,optional):null,
        h("p",null,a.separate?"Separat sparkonto. Överföringar går från lönekontot. Betalningar dras direkt härifrån.":"Öronmärkt på lönekontot. Avsättningen är en budgetpost."),
        h("p",null,h("strong",null,cap(MONTHS[d.month-1])+" "+d.year+" · Bokfört "),
          "Insatt ",amtSpan(c.actual_in,{plus:true})," · Uttag ",amtSpan(-c.actual_out),
          " · Förändring ",amtSpan(c.actual_net,{plus:true})),
        a.budget_only?null:h("p",null,"Ingående ",fmt(c.actual_opening)," · Utgående ",fmt(c.actual_closing),
          c.check!=null?" (avstämt)":""),
        h("p",{class:"small muted"},"Enligt plan · Avsättning ",fmt(c.added)," · Uttag ",fmt(-c.paid),
          " · Saldo ",fmt(c.closing)),
        h("div",{class:"row"},
          d.items.filter(i=>i.kind==="reserve_alloc" && i.account_id===a.id).map(i=>
            h("button",{class:"btn",onclick:()=>itemDialog(d,i)},"Ändra avsättning · "+i.label)),
          !a.archived && !d.items.some(i=>i.kind==="reserve_alloc" && i.account_id===a.id)?
            h("button",{class:"btn",onclick:()=>itemDialog(d,null,"reserve_alloc",a.id)},"Lägg till avsättning"):null,
          !optional && a.opening==null?h("button",{class:"btn",onclick:()=>openingDialog(a,d)},"Ange ingångssaldo"):null,
          a.archived && c.check==null?null:h("button",{class:"btn",onclick:()=>reconcile(d,a)},a.archived?"Visa avstämning":"Stäm av saldo"),
          h("button",{class:"btn",onclick:()=>accountDialog(a)},"Ändra konto"),
          a.archived?null:h("button",{class:"btn",onclick:()=>itemDialog(d,null,"reserve_payment",a.id)},"Ny betalning")),
        short?h("p",{class:"neg"},"Planerat underskott i "+period([short.year,short.month])+" · "+fmt(short.closing)):null,
        calendarLedger(o.plan,d.month),
        o.annual?h("p",{class:"small muted"},(a.annual_cost!=null?"Angiven årskostnad ":"Uttag enligt plan "+d.year+" · ")+fmt(o.annual)+
          " · Förslag per månad "+fmt(o.monthly)+" · Årsmarginal med nuvarande återkommande avsättning "+fmt(o.margin)):null);
      return detail;
    }));
}

function reconcile(d,a) {
  const overview=!!a.overview;
  const rows=overview?[a.overview.current]:a.ledger.filter(r=>r.exists && (r.check!=null ||
    (!a.archived && (!a.opening_year || a.opening_year<r.year || a.opening_month<=r.month))));
  if(!rows.length) return toast("Skapa månaden först eller välj ett år då kontot är aktivt.",true);
  const choices=rows.map(r=>[r.month,period([r.year,r.month])]);
  const initial=rows.find(r=>r.month===d.month);
  if(!initial) choices.unshift(["","Välj månad…"]);
  const month=select(choices,initial?.month??"");
  const amount=amountInput(null);
  const diff=h("p",{"aria-live":"polite"});
  const selected=()=>rows.find(r=>r.month===+month.value);
  const preview=()=>{
    const r=selected();
    if(!r) { diff.textContent=""; return; }
    try {
      const value=readAmount(amount);
      diff.textContent="Beräknat saldo "+fmt(r.before_check)+" · Differens "+
        (value==null || r.before_check==null?"okänd":fmt(value-r.before_check,{plus:true}));
    } catch { diff.textContent="Kontrollera beloppet."; }
  };
  const save=async remove=>{
    const r=selected();
    if(!r) throw new Error("Välj månad.");
    if(remove && !await confirmDialog("Ångra avstämning",period([d.year,r.month])+" återgår till beräknat saldo "+fmt(r.before_check)+".","Ångra avstämning",true)) return false;
    const updated=await api("POST","/api/accounts/"+a.id+"/check",{
      year:d.year,month:r.month,balance:remove?null:readAmount(amount,{allowEmpty:false}),
      before:r.check??null,expected:r.before_check,revision:a.revision});
    if(overview) renderMonth(updated); else route();
    toast(remove?"Avstämningen är borttagen":"Slutsaldot är sparat");
  };
  const modal=dialog("Stäm av "+a.name,h("div",null,
    overview?h("p",null,period([d.year,d.month])):field("Månad",month),
    h("p",null,"Ange saldot vid månadens slut. Det blir nästa månads ingångssaldo. Budgeten och tidigare månader är oförändrade."),
    field("Avstämt slutsaldo",amount),diff),[
      {label:"Ångra avstämning",cls:"danger",onClick:()=>save(true)},
      {label:"Avbryt"},{label:"Spara",cls:"primary",onClick:()=>save(false)}]);
  const load=()=>{
    const r=selected();
    amount.value=fmtIn(r?.check??r?.before_check);
    amount.disabled=!r;
    modal.el.querySelector(".d-foot .danger").hidden=r?.check==null;
    modal.el.querySelector(".d-foot .primary").hidden=!!a.archived;
    amount.readOnly=!!a.archived;
    preview();
  };
  month.onchange=load;
  amount.oninput=preview;
  load();
}

// Kontofliken och månadskortet använder samma tolv rader.
function calendarLedger(rows, month) {
  const year=rows[0].year;
  function value(booked, plan, signed=false) {
    return h("div",{class:"ledger-value"},
      amtSpan(booked,{plus:signed}),
      plan!==booked ? h("div",{class:"small muted"},"Plan ",amtSpan(plan,{plus:signed})) : null);
  }
  function entry(r) {
    const name=cap(MONTHS[r.month-1]);
    const payments=r.items.filter(i=>i.kind==="reserve_payment");
    const cell=(title,content)=>h("td",{class:"r","data-title":title},content);
    return h("tr",{"data-month":r.month,"aria-current":month===r.month?"date":null},
      h("td",null,
        h("a",{href:"#/manad/"+year+"/"+r.month,onclick:e=>{
          const modal=e.target.closest("dialog");
          if(modal){modal.close();modal.remove();}
        }},name),
        !r.exists?h("span",{class:"badge"},"Ej skapad"):null,
        r.start && r.opening!=null?h("div",{class:"small muted"},"Ingång ",fmt(r.opening)):null,
        r.check!=null?h("div",null,h("span",{class:"badge good"},"Avstämt"),
          h("div",{class:"small"},"Differens ",amtSpan(r.difference,{plus:true}))):null,
        (r.transfers||[]).map(t=>h("div",{class:"small"},t.label," ",amtSpan(t.delta,{plus:true}))),
        payments.map(i=>h("div",{class:"small payment-detail"},
          i.label||"Uttag"," · ",i.booked?"Bokfört ":"Planerat ",amtSpan(-i.amount)))),
      cell("Insatt",value(r.actual_in,r.added,true)),
      cell("Uttag",value(-r.actual_out,-r.paid)),
      cell("Förändring",value(r.actual_net,r.planned_net,true)),
      cell("Saldo",value(r.actual_closing,r.closing)));
  }
  return h("div",{class:"ledger-year"},
    h("h3",null,"Januari–december "+year),
    h("p",{class:"small muted"},"Bokförda belopp visas först. Plan visas under när den skiljer sig. Förändring är insättningar minus uttag. En avstämning ersätter månadens slutsaldo."),
    h("p",{class:"small"},"Ingående saldo i januari · ",amtSpan(rows[0].actual_opening)),
    h("div",{class:"tablewrap"},h("table",{class:"year-ledger","aria-label":"Kontohistorik "+year},
      h("thead",null,h("tr",null,["Månad","Insatt","Uttag","Förändring","Saldo"].map((x,i)=>h("th",{class:i?"r":null},x)))),
      h("tbody",null,rows.map(entry)))));
}
