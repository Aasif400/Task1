const $ = (id) => document.getElementById(id);
const number = new Intl.NumberFormat('en-US');
const money = new Intl.NumberFormat('en-US', {style:'currency',currency:'USD',maximumFractionDigits:0});
const pct = (n) => `${(n * 100).toFixed(2)}%`;
let debounce;

async function load() {
  const params = new URLSearchParams();
  if ($('service').value) params.set('service', $('service').value);
  if ($('start').value) params.set('start', $('start').value);
  if ($('end').value) params.set('end', $('end').value);
  if ($('query').value.trim()) params.set('q', $('query').value.trim());
  $('error').hidden = true;
  try {
    const response = await fetch(`/api/data?${params}`);
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error || 'Could not load usage data');
    render(payload);
  } catch (err) {
    $('error').textContent = `Unable to load the dashboard: ${err.message}`;
    $('error').hidden = false;
  }
}

function render(data) {
  const s = data.summary;
  if (!$('service').dataset.ready) {
    for (const service of data.services) {
      const option = document.createElement('option'); option.value = service;
      option.textContent = service; $('service').append(option);
    }
    $('service').dataset.ready = 'true';
    $('start').min = data.min_date || ''; $('start').max = data.max_date || '';
    $('end').min = data.min_date || ''; $('end').max = data.max_date || '';
    $('updated-date').textContent = data.max_date || '—';
  }
  $('requests').textContent = number.format(s.requests);
  $('records').textContent = `${number.format(s.records)} daily rows`;
  $('error-rate').textContent = pct(s.error_rate);
  $('error-count').textContent = `${number.format(s.errors)} errors`;
  $('latency').textContent = s.p95_ms == null ? '—' : `${number.format(s.p95_ms)} ms`;
  $('latency-samples').textContent = `${number.format(s.latency_samples)} samples`;
  $('spend').textContent = money.format(s.spend);
  $('period-note').textContent = s.days ? `${s.days} day${s.days===1?'':'s'} · ${s.daily[0].date} – ${s.daily.at(-1).date}` : 'No matching data';
  const q = data.quality;
  const findings = [];
  if (q.duplicates_removed) findings.push(`${q.duplicates_removed} exact duplicate row${q.duplicates_removed===1?'':'s'} removed`);
  if (q.service_names_normalized) findings.push(`${q.service_names_normalized} service name normalized`);
  if (q.missing_latency) findings.push(`${q.missing_latency} missing latency value${q.missing_latency===1?'':'s'} excluded from averages`);
  if (q.negative_cost_rows) findings.push(`${q.negative_cost_rows} negative cost entry excluded from tracked spend`);
  if (q.invalid_rows_removed) findings.push(`${q.invalid_rows_removed} invalid row${q.invalid_rows_removed===1?'':'s'} skipped`);
  $('quality').textContent = `Data checks · ${findings.join(' · ') || 'No issues found'}`;
  $('quality').hidden = !findings.length;
  const alert = s.alert;
  $('insight').hidden = !alert;
  if (alert) {
    const delta = (alert.delta_error_rate*100).toFixed(2);
    $('insight-copy').textContent = `${alert.service} error rate is up ${delta} percentage points over its prior 7 days (${pct(alert.prior_error_rate)} → ${pct(alert.recent_error_rate)}). Check the latest deploys and dependency health.`;
  }
  drawChart(s.daily);
  drawServices(s.services);
}

function drawChart(rows) {
  const host = $('chart');
  $('axis-start').textContent = rows[0]?.date || '—';
  $('axis-end').textContent = rows.at(-1)?.date || '—';
  if (!rows.length) { host.innerHTML = '<div class="empty">No data for these filters</div>'; return; }
  const W=660,H=185,L=46,R=8,T=12,B=12, plotW=W-L-R, plotH=H-T-B;
  const max = Math.max(.01, ...rows.map(x=>x.error_rate))*1.15;
  const points=rows.map((r,i)=>({x:L+(rows.length===1?plotW/2:i*plotW/(rows.length-1)),y:T+plotH-(r.error_rate/max)*plotH,r}));
  const line=points.map((p,i)=>`${i?'L':'M'} ${p.x.toFixed(1)} ${p.y.toFixed(1)}`).join(' ');
  const area=`${line} L ${points.at(-1).x} ${T+plotH} L ${points[0].x} ${T+plotH} Z`;
  const ticks=[0,max/3,max*2/3,max];
  const grids=ticks.map(v=>{const y=T+plotH-(v/max)*plotH;return `<line x1="${L}" x2="${W-R}" y1="${y}" y2="${y}" stroke="#eef0f4"/><text x="${L-8}" y="${y+3}" text-anchor="end" fill="#a1a4b1" font-size="9">${(v*100).toFixed(1)}%</text>`}).join('');
  const dots=points.map(p=>`<circle cx="${p.x}" cy="${p.y}" r="2.6" fill="#786de9"><title>${p.r.date}: ${pct(p.r.error_rate)}</title></circle>`).join('');
  host.innerHTML=`<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" aria-label="Daily error rate chart">${grids}<path d="${area}" fill="#786de9" opacity=".09"/><path d="${line}" fill="none" stroke="#786de9" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>${dots}</svg>`;
}

function drawServices(services) {
  const body=$('service-rows');
  const sorted=[...services].sort((a,b)=>b.error_rate-a.error_rate);
  $('service-count').textContent=`${sorted.length} service${sorted.length===1?'':'s'}`;
  if(!sorted.length){body.innerHTML='<tr><td colspan="4" class="empty">No matching services</td></tr>';return;}
  const max=Math.max(...sorted.map(s=>s.error_rate),0.0001);
  body.innerHTML=sorted.map(s=>`<tr><td class="service-name">${escapeHtml(s.service)}</td><td><span class="rate-cell"><span class="rate-track"><span class="rate-fill" style="display:block;width:${Math.max(3,s.error_rate/max*100)}%"></span></span>${pct(s.error_rate)}</span></td><td>${s.p95_ms==null?'—':`${number.format(s.p95_ms)} ms`}</td><td>${money.format(s.spend)}</td></tr>`).join('');
}
function escapeHtml(value){return value.replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}

for(const id of ['service','start','end']) $(id).addEventListener('change',load);
$('query').addEventListener('input',()=>{clearTimeout(debounce);debounce=setTimeout(load,180);});
$('refresh').addEventListener('click',load);
$('reset').addEventListener('click',()=>{$('service').value='';$('start').value='';$('end').value='';$('query').value='';load();});
load();
