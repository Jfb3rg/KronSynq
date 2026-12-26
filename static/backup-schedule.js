"use strict";

function backupSchedule() {
  const endpoint = "/api/backup-schedule";
  const choices = [["off","Av"], ["daily","Dagligen"], ["weekly","Veckovis"], ["monthly","Månadsvis"]];
  const days = ["Måndag","Tisdag","Onsdag","Torsdag","Fredag","Lördag","Söndag"];
  const when = value => value.replace("T", " kl. ");
  const size = n => new Intl.NumberFormat("sv-SE", {maximumFractionDigits: 1}).format(n/1024) + " KiB";
  const box = h("div", {class:"schedule"});
  const notice = h("div", {role:"status", class:"small"});
  const form = h("details");
  box.append(form, notice);

  function show(state) {
    const cfg = state.settings;
    const title = "Automatisk säkerhetskopiering";
    const summary = h("summary",null,title," · ",choices.find(([key])=>key===cfg.frequency)[1]);
    form.oninput = () => { summary.textContent = title + " · Ej sparat"; };
    const frequency = select(choices, cfg.frequency);
    const time = h("input", {type:"time", value:cfg.time, required:true});
    const weekday = select(days.map((day,i)=>[i,day]), cfg.weekday);
    const day = h("input", {type:"number", min:1, max:31, required:true, value:cfg.day});
    const prune = h("input", {type:"checkbox", checked:cfg.keep > 0});
    const keep = h("input", {type:"number", min:1, max:9999, required:true, value:cfg.keep || 10});
    const clock = field("Tid på servern", time);
    const week = field("Veckodag", weekday);
    const month = field("Dag i månaden", day);
    const short = h("p", {class:"small muted"}, "Saknas dagen väljs månadens sista dag.");
    const limit = field("Antal automatiska kopior att behålla", keep);
    const cleanup = h("div", null, h("label", {class:"check"}, prune, "Ta bort äldre automatiska kopior"), limit,
      h("p", {class:"small muted"}, "Manuella kopior och skyddskopior behålls alltid."));
    function sync() {
      const mode = frequency.value;
      clock.hidden = cleanup.hidden = mode === "off";
      month.hidden = short.hidden = mode !== "monthly";
      week.hidden = mode !== "weekly";
      limit.hidden = !prune.checked;
    }
    frequency.onchange = prune.onchange = sync;
    sync();
    const review = h("button", {class:"btn", onclick:async()=>{
      const on = frequency.value !== "off";
      const remove = on && prune.checked;
      if ((on && !time.reportValidity()) || (!month.hidden && !day.reportValidity()) ||
          (remove && !keep.reportValidity())) return;
      const settings = {frequency:frequency.value, time:on ? time.value : cfg.time,
        weekday:Number(weekday.value), day:month.hidden ? cfg.day : day.valueAsNumber, keep:remove ? keep.valueAsNumber : 0};
      const draft = {settings, revision:state.revision};
      const description = frequency.selectedOptions[0].textContent;
      review.disabled = true;
      try {
        const plan = await api("POST",endpoint+"/preview",draft,{quiet:true});
        if (!form.isConnected) return;
        const pw = h("input", {type:"password", required:true, autocomplete:"current-password"});
        dialog("Granska säkerhetskopiering", h("div",{class:"backup-name"},
          h("p",null,on ? description + " · Nästa kopia " + when(plan.due) + " i " + plan.path :
            "Automatisk säkerhetskopiering stängs av. Alla befintliga kopior ligger kvar."),
          on ? h("p",null,"Automatiska kopior som schemat hanterar i mappen ",plan.count," · ",size(plan.size)) : null,
          remove ? [
            h("p",null,"Antal som behålls efter varje lyckad körning ",settings.keep," inklusive den nya kopian."),
            h("p",{class:plan.remove ? "warn" : ""},"Efter nästa verifierade kopia kan högst ",plan.remove,
              " äldre kopior tas bort · ",size(plan.bytes),". Inget raderas nu."),
            field("Bekräfta gallring med lösenord",pw)
          ] : on ? h("p",null,"Alla kopior behålls.") : null),
          [{label:"Avbryt"},{label:"Spara schema",cls:"primary",onClick:async()=>{
            if (remove && !pw.reportValidity()) return false;
            const updated = await api("POST",endpoint,{...draft,token:plan.token,password:remove ? pw.value : undefined},{quiet:true});
            form.open = false;
            show(updated);
            toast("Schemat sparades.");
          }}]);
      } catch(e) { notice.className="small warn"; notice.textContent=e.message; }
      finally { review.disabled = false; }
    }},"Granska schema");
    form.replaceChildren(summary,
      h("div",{class:"grid2"},field("Intervall",frequency),clock,week,month),short,
      h("p",{class:"small muted"},"Serverns tidszon ",state.zone,
        ". Vid omstart tas en missad körning igen."),cleanup,review);
    notice.className = "small";
    notice.replaceChildren();
    if (state.error) notice.append(h("div",{class:"warn"},state.error));
    if (state.retry) notice.append(h("div",null,"Nytt försök ",when(state.retry)));
    else if (state.due) notice.append(h("div",null,"Nästa kopia ",when(state.due)));
    if (state.last_ok) notice.append(h("div",null,"Senaste automatiska kopia ",when(state.last_ok)));
  }
  async function load() {
    try { show(await api("GET",endpoint,undefined,{quiet:true})); }
    catch (e) {
      notice.replaceChildren(h("p",{class:"warn"},"Kunde inte hämta schemat. ",e.message),
        h("button",{class:"btn",onclick:load},"Hämta schema igen"));
    }
  }
  load();
  return box;
}
