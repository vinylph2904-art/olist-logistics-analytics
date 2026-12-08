const $ = (id) => document.getElementById(id);
const number = (value) => new Intl.NumberFormat('en-US').format(Number(value || 0));
const decimal = (value, digits = 1) => new Intl.NumberFormat('en-US', {minimumFractionDigits: digits, maximumFractionDigits: digits}).format(Number(value));
const percent = (part, total) => total ? `${decimal(100 * Number(part) / Number(total), 2)}%` : '—';
const categoryLabels = {'<missing>':'Uncategorized', pc_gamer:'Gaming PCs',
  portateis_cozinha_e_preparadores_de_alimentos:'Portable kitchen appliances and food preparation'};
const categoryLabel = key => categoryLabels[key] || key.replaceAll('_', ' ');
const monthLabel = key => new Intl.DateTimeFormat('en-US', {month:'short',year:'numeric',timeZone:'UTC'})
  .format(new Date(Date.UTC(Math.floor(key / 100), key % 100 - 1)));
const pageInfo = {
  overview:'Logistics Overview', delivery:'Order Fulfillment', products:'Delivery Performance',
  customers:'Customer Experience', predictions:'Delivery Risk Assessment', details:'Order Details',
};

function showNotice(message, error = false) {
  const node = $('notice');
  node.textContent = message;
  node.classList.toggle('show', Boolean(message));
  node.classList.toggle('error', error);
}

function currentPage() { return pageInfo[location.hash.slice(1)] ? location.hash.slice(1) : 'overview'; }

function showPage() {
  hideChartTooltip();
  const page = currentPage();
  const previous=document.body.dataset.activePage;
  if(previous==='products'&&page!=='products'&&!(page==='details'&&opDrillContext?.from==='products')){
    delete opStates.products?.overviewContext;
  }
  if(previous==='details'&&page!=='details')opDrillContext=null;
  document.body.dataset.activePage = page;
  document.querySelectorAll('[data-page]').forEach(node => {
    node.hidden = !node.dataset.page.split(' ').includes(page);
  });
  document.querySelectorAll('[data-nav]').forEach(node => {
    const active = node.dataset.nav === page;
    node.classList.toggle('active',active);
    if (active) node.setAttribute('aria-current','page');
    else node.removeAttribute('aria-current');
  });
  $('pageTitle').textContent = pageInfo[page];
  const historical = page === 'predictions';
  $('updatedAt').hidden = historical || page === 'details';
  $('dataBadge').lastChild.textContent = historical ? ' Historical simulation' : ' Historical data';
  $('footerSource').textContent = historical ? 'Source: saved model predictions'
    : 'Source: Olist Gold warehouse · Purchase date';
  $('footerScope').textContent = historical ? 'Historical simulation' : 'Historical observations';
  if (page === 'overview') loadOverview();
  else openTacticalPage(page);
}

async function initialize() {
  $('overviewGrain').addEventListener('change', () => {
    overviewControls['overview-trends'].grain=$('overviewGrain').value;
    refreshOverviewTrends();
  });
  $('overviewStateMetric').addEventListener('change', () => {
    overviewControls['state-ranking'].metric=$('overviewStateMetric').value;
    if (overviewData) renderLogisticsStates(overviewData.logistics_overview.states);
  });
  window.addEventListener('hashchange', () => {showPage(); window.scrollTo({top:0,behavior:'smooth'});});
  showPage();
  try {
    const metadata = await json('/api/options');
    $('updatedAt').textContent = `Warehouse updated: ${metadata.database_updated_at.replace('T',' ')}`;
  } catch {
    $('updatedAt').hidden = true;
  }
}

const overviewControls={'overview-trends':{grain:'month'},'state-ranking':{metric:'orders'}};
let overviewData, overviewChoices, overviewRequest = 0, overviewTrendRequest = 0;

function overviewParams(filters) {
  const query = new URLSearchParams({start:filters.start, end:filters.end, category:filters.category});
  for (const state of filters.customer_states) query.append('customer_state', state);
  for (const state of filters.seller_states) query.append('seller_state', state);
  if(filters.seller_search)query.set('seller_search',filters.seller_search);
  return query;
}

function overviewChecked(id) {
  return Array.from($(id).querySelectorAll('input:checked'), input => input.value);
}

function updateOverviewSelection(id) {
  const values = overviewChecked(id);
  $(id).querySelector('summary small').textContent = values.length ? values.join(', ') : 'All';
}

function fillOverviewStates(id, values) {
  const control = $(id);
  const list = control.querySelector('.overview-state-options');
  for (const value of values) {
    const label = document.createElement('label');
    const input = document.createElement('input');
    input.type = 'checkbox';
    input.value = value;
    label.append(input, value);
    list.append(label);
  }
  control.querySelector('input[type=search]').addEventListener('input', event => {
    const fragment = event.target.value.trim().toLowerCase();
    for (const label of list.children) label.hidden = !label.textContent.toLowerCase().includes(fragment);
  });
  control.addEventListener('toggle', () => {
    if (!control.open) return;
    document.querySelectorAll('.overview-multi[open]').forEach(other => {
      if (other !== control) other.open = false;
    });
  });
}

function setOverviewDates(start, end) {
  $('overviewStart').value = start < overviewChoices.first_date ? overviewChoices.first_date : start;
  $('overviewEnd').value = end > overviewChoices.last_date ? overviewChoices.last_date : end;
}

function applyOverviewDates(){
  const start=$('overviewStart'),end=$('overviewEnd');
  if(!start.checkValidity()||!end.checkValidity()||start.value>end.value){
    showNotice('Choose a valid date range within the Olist dataset.',true);return;
  }
  saveDashboardFilters('overview',null,{start:start.value,end:end.value});
  refreshOverview();
}

function syncOverviewFilters(){
  const filters=activeDashboardFilters('overview');
  setOverviewDates(filters.start,filters.end);
  for(const input of $('overviewCustomers').querySelectorAll('input[type=checkbox]'))input.checked=filters.customer_states.includes(input.value);
  updateOverviewSelection('overviewCustomers');
}

function applyOverviewFilterChanges(changes){
  saveDashboardFilters('overview',null,changes);
  syncOverviewFilters();
  refreshOverview();
}

function overviewMonthEnd(year, month) {
  return new Date(Date.UTC(year, month, 0)).toISOString().slice(0, 10);
}

function focusOverviewMonth(key) {
  const year = Math.floor(key / 100), month = key % 100;
  const start = `${year}-${String(month).padStart(2, '0')}-01`;
  const end = overviewMonthEnd(year, month);
  setOverviewDates(start < $('overviewStart').value ? $('overviewStart').value : start,
    end > $('overviewEnd').value ? $('overviewEnd').value : end);
  applyOverviewDates();
}

function focusOverviewPeriod(period, grain) {
  if (grain === 'month') return focusOverviewMonth(Number(period.slice(0,7).replace('-', '')));
  const until = new Date(period + 'T00:00:00Z');
  if (grain === 'week') until.setUTCDate(until.getUTCDate() + 6);
  if(grain==='quarter'||grain==='year'){
    until.setUTCMonth(until.getUTCMonth()+(grain==='quarter'?3:12),0);
  }
  const end = until.toISOString().slice(0,10);
  setOverviewDates(period < $('overviewStart').value ? $('overviewStart').value : period,
    end > $('overviewEnd').value ? $('overviewEnd').value : end);
  applyOverviewDates();
}

function setupOverviewSlicers(choices) {
  overviewChoices = choices;
  for (const id of ['overviewStart', 'overviewEnd']) {
    $(id).min = choices.first_date;
    $(id).max = choices.last_date;
  }
  setOverviewDates(choices.start, choices.end);
  fillOverviewStates('overviewCustomers', choices.customer_states);
  $('logisticsFilters').addEventListener('submit', event => event.preventDefault());
  $('logisticsFilters').addEventListener('change', event => {
    const target = event.target;
    if (target.type === 'search') return;
    const multi = target.closest('.overview-multi');
    if(multi){
      updateOverviewSelection(multi.id);
      saveDashboardFilters('overview',null,{customer_states:overviewChecked(multi.id)});
      refreshOverview();
    }else if(target.type==='date')applyOverviewDates();
  });
  $('overviewReset').addEventListener('click', () => {
    $('overviewGrain').value = 'month';
    $('overviewStateMetric').value = 'orders';
    overviewControls['overview-trends'].grain='month';
    overviewControls['state-ranking'].metric='orders';
    applyOverviewFilterChanges(clearedDashboardFilters('overview',null,true));
  });
  document.addEventListener('click', event => {
    document.querySelectorAll('.overview-multi[open]').forEach(control => {
      if (!control.contains(event.target)) control.open = false;
    });
  });
}

async function loadOverview() {
  try {
    if (!overviewChoices) {
      const choices=await loadDashboardFilters();
      if(!overviewChoices)setupOverviewSlicers(choices);
    }
    if(currentPage()==='overview'){syncOverviewFilters();await refreshOverview();}
  } catch (error) {
    if (currentPage() === 'overview') showNotice(error.message, true);
  }
}

async function refreshOverview() {
  const request = ++overviewRequest;
  const filters=activeDashboardFilters('overview');
  renderFilterChips($('overviewFilterChips'),'overview',null,filters,{
    remove:applyOverviewFilterChanges,clear:()=>applyOverviewFilterChanges(clearedDashboardFilters('overview')),
  });
  showNotice('');
  const finishKpis=startFilterLoading($('logisticsKpis'),'cards',5);
  const finishCharts=[...document.querySelectorAll('.logistics-overview .logistics-panel')]
    .map(panel=>startFilterLoading(panel,'visual',1));
  const finish=()=>{finishKpis();finishCharts.forEach(done=>done());};
  try {
    const query = overviewParams(filters);
    query.set('grain', overviewControls['overview-trends'].grain);
    const result = await json(`/api/logistics-overview?${query}`);
    if (request !== overviewRequest || currentPage() !== 'overview') return;
    finish();
    overviewData = result;
    renderLogisticsOverview(result);
    showNotice('');
    if(result.logistics_overview.grain!==overviewControls['overview-trends'].grain)refreshOverviewTrends();
  } catch (error) {
    if (request === overviewRequest && currentPage() === 'overview') showNotice(error.message, true);
  }finally{finish();}
}

async function refreshOverviewTrends(){
  if(!overviewData||$('logisticsKpis').hasAttribute('aria-busy'))return;
  const request=++overviewTrendRequest,generation=overviewRequest;
  const group=document.querySelector('[data-group-id="overview-trends"]');
  const finish=startFilterLoading(group,'scope',2);
  try{
    const query=overviewParams(overviewData.filters);
    query.set('grain',overviewControls['overview-trends'].grain);query.set('scope','trends');
    const data=await json('/api/logistics-overview?'+query);
    if(request!==overviewTrendRequest||generation!==overviewRequest||currentPage()!=='overview')return;
    finish();
    renderLogisticsTrend(data.trend,data.grain);
    renderLogisticsLeadTime(data.lead_history,data.grain);
  }catch(error){
    if(request===overviewTrendRequest&&generation===overviewRequest&&currentPage()==='overview')showNotice(error.message,true);
  }finally{
    finish();
  }
}

initialize();
