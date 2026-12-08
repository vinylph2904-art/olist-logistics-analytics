const opViews = {delivery:'fulfillment',products:'delivery',customers:'customers',predictions:'risk'};
const opViewsText = {delivery:'Delivery',fulfillment:'Fulfillment',customers:'Customer Experience',risk:'Risk Assessment'};
const opDims = {customer_state:'Customer State',seller_state:'Seller State',seller:'Seller',category:'Category'};
const opStages = {approval:'Approval',processing:'Processing',transit:'Transit'};
const opOutcomes = {on_time:'On time',late:'Late'};
const opZones = {green:'Green',yellow:'Yellow',red:'Red',manual_call:'Manual review',automated_message:'Automated reminder',none:'Monitor'};
const riskColors = {green:'#268066',yellow:'#a87319',red:'#b33f60'};
const riskActions = {none:riskColors.green,automated_message:riskColors.yellow,manual_call:riskColors.red};
const opColors = ['#2d68cb','#77a9ef','#233e7b','#a44866','#9e6c2a'];
const opBands = ['delay_1_2','delay_3_6','delay_7_13','delay_14_plus'];
const opBandNames = ['1–2 days','3–6 days','7–13 days','14+ days'];
const opStates = {};
const trendGrains={day:'Daily',month:'Monthly',quarter:'Quarterly',year:'Yearly'};
const controlDefaults={
  'fulfillment-stage':{stage:'processing'}, 'stage-ranking':{segment:'seller_state'}, 'stage-trend':{grain:'month'},
  'delivery-analysis':{dimension:'customer_state'}, 'distance-performance':{metric:'late_rate'}, 'origin-ranking':{metric:'late'},
  'review-analysis':{metric:'score'}, 'review-trend':{grain:'month'}, 'review-ranking':{segment:'customer_state'},
  'action-workload':{grain:'week'}, 'risk-concentration':{segment:'customer_state'},
};
let opOptions, opBusy = 0, opDrillContext;
const opPct = x => x == null ? '—' : decimal(x,1)+'%';
const opDays = x => x == null ? '—' : decimal(x,1)+' days';
const opRatio = (n,d) => d ? n/d*100 : null;
const opLabel = x => x === '<missing>' ? 'Unknown' : categoryLabel(String(x ?? ''));
const opMonth = key => String(key).slice(4)+'/'+String(key).slice(2,4);

function opNode(tag,cls,text) {
  const node = document.createElement(tag);
  if (cls) node.className=cls;
  if (text != null) node.textContent=text;
  return node;
}
function opButton(text,action,cls='logistics-link') {
  const button=opNode('button',cls,text); button.type='button'; button.addEventListener('click',action); return button;
}
function opSelect(label,choices,value,action) {
  const field=opNode('label','tactical-field',label), select=opNode('select');
  for (const [key,title] of Object.entries(choices)) select.add(new Option(title,key));
  select.value=value;select.onchange=()=>action(select.value);field.append(select);return field;
}
function opModel(page) {
  if(!opStates[page]){
    const view=opViews[page]||'delivery';
    opStates[page]={view,controls:structuredClone(controlDefaults),detailOutcomes:{},zone:'all',
      search:'',detail_status:'all',sort:'order_id',direction:'asc',page_index:1};
  }
  return opStates[page];
}
function opFilterContext(page,state){
  return page==='details'?opDrillContext:page==='products'?state.overviewContext:null;
}
function syncOpFilters(page,state){
  state.filters=activeDashboardFilters(page,state.view,opFilterContext(page,state)?.filters);
}
function changeOpFilters(page,state,changes,rebuild=false){
  const context=opFilterContext(page,state);
  if(context)Object.assign(context.filters,changes);
  else saveDashboardFilters(page,state.view,changes);
  state.page_index=1;
  syncOpFilters(page,state);
  if(rebuild)opFilterBar(page,state);
  refreshTactical();
}
function clearOpFilters(page,state,toDefault){
  if(page==='details'){
    if(opDrillContext){opDrillContext.query={};opDrillContext.label='';}
    clearTimeout(state.searchTimer);
    Object.assign(state,{search:'',detail_status:'all',sort:'order_id',direction:'asc'});
    state.detailOutcomes[state.view]='all';
  }else{
    state.zone='all';
    if(toDefault)state.controls=structuredClone(controlDefaults);
  }
  changeOpFilters(page,state,clearedDashboardFilters(page,state.view,toDefault),true);
}
function opOutcomeOptions(view){
  return view==='risk'?{red:'Red',yellow:'Yellow',green:'Green'}
    :view==='fulfillment'?{true:'Dispatched on time',false:'Dispatched late'}:opOutcomes;
}
function renderOpFilterChips(page,state){
  const additional=[],redraw=()=>{state.page_index=1;opFilterBar(page,state);refreshTactical();};
  if(page==='details'){
    if(state.detail_status!=='all')additional.push(['Outcome',opOutcomeOptions(state.view)[state.detail_status],()=>{
      state.detail_status='all';redraw();
    }]);
    if(state.search.trim())additional.push(['Order ID',state.search.trim(),()=>{
      clearTimeout(state.searchTimer);state.search='';redraw();
    }]);
    if(opDrillContext?.label)additional.push(['Drill-through',opDrillContext.label,()=>{
      opDrillContext.query={};opDrillContext.label='';redraw();
    }]);
  }
  if(page==='predictions'&&state.zone!=='all')additional.push(['Risk Zone',opZones[state.zone],()=>{
    state.zone='all';refreshTactical({zoneOnly:true});
  }]);
  renderFilterChips($('tacticalFilterChips'),page,state.view,state.filters,{
    remove:changes=>changeOpFilters(page,state,changes,true),clear:()=>clearOpFilters(page,state,false),additional,
  });
}
function opMulti(label,choices,selected,action) {
  const details=opNode('details','overview-multi'), summary=opNode('summary','',label);
  const count=opNode('small','',selected.join(', ')||'All');summary.append(count);
  const menu=opNode('div','overview-multi-menu'), list=opNode('div','overview-state-options'), search=opNode('input');
  search.type='search';search.placeholder='Search states';search.setAttribute('aria-label','Search '+label);
  for (const value of choices) {
    const option=opNode('label'), input=opNode('input');input.type='checkbox';input.value=value;input.checked=selected.includes(value);
    input.onchange=()=>{const values=Array.from(list.querySelectorAll('input:checked'),node=>node.value);
      count.textContent=values.join(', ')||'All';action(values);};option.append(input,value);list.append(option);
  }
  search.oninput=()=>{for(const label of list.children)label.hidden=!label.textContent.toLowerCase().includes(search.value.toLowerCase());};
  menu.append(search,list);details.append(summary,menu);return details;
}
function opFilterBar(page,state) {
  const holder=$('tacticalFilters');holder.replaceChildren();holder.onsubmit=e=>e.preventDefault();
  const toolbar=$('detailsToolbar');
  toolbar.hidden=page!=='details';
  toolbar.replaceChildren();
  syncOpFilters(page,state);
  const keys=filterKeys(page,state.view);
  const update=(key,value)=>changeOpFilters(page,state,{[key]:value});
  if(page==='details'){
    holder.append(opSelect('Detail View',opViewsText,state.view,value=>{
      if(!opDrillContext)state.detailOutcomes[state.view]=state.detail_status;
      opDrillContext=null;
      Object.assign(state,{view:value,detail_status:state.detailOutcomes[value]||'all',sort:'order_id',page_index:1});
      opFilterBar(page,state);refreshTactical();
    }));
    const label=opNode('label','details-search'), input=opNode('input');
    const icon=svgElement('svg',{viewBox:'0 0 24 24','aria-hidden':'true',fill:'none',stroke:'currentColor','stroke-width':2});
    icon.append(svgElement('circle',{cx:10,cy:10,r:6}),svgElement('path',{d:'M14.5 14.5 20 20','stroke-linecap':'round'}));
    input.type='search';input.placeholder='Search Order ID';input.setAttribute('aria-label','Search Order ID');
    input.value=state.search;input.oninput=()=>{
      state.search=input.value;state.page_index=1;renderOpFilterChips(page,state);clearTimeout(state.searchTimer);state.searchTimer=setTimeout(()=>{if(currentPage()==='details')refreshTactical();},280);
    };label.append(icon,input);toolbar.append(label);
  }
  const range=opNode('fieldset','overview-date-range');
  range.append(opNode('legend','',state.view==='risk'?'Scoring Period':'Purchase Period'));
  const start=opNode('input'),end=opNode('input');
  for (const [input,key,label] of [[start,'start','Start date'],[end,'end','End date']]) {
    input.type='date';input.setAttribute('aria-label',label);input.value=state.filters[key];
    input.min=state.view==='risk'?opOptions.risk_period?.start||opOptions.first_date:opOptions.first_date;
    input.max=state.view==='risk'?opOptions.risk_period?.end||opOptions.last_date:opOptions.last_date;
    input.onchange=()=>{if(!start.checkValidity()||!end.checkValidity()||start.value>end.value){showNotice('Choose a valid date range.',true);return;}changeOpFilters(page,state,{start:start.value,end:end.value});};
  }
  range.append(start,'–',end);
  holder.append(range,opMulti('Customer State',opOptions.customer_states,state.filters.customer_states,values=>update('customer_states',values)));
  if(keys.includes('seller_states'))holder.append(opMulti('Seller State',opOptions.seller_states,state.filters.seller_states,values=>update('seller_states',values)));
  const more=keys.includes('seller_search')?opNode('details','tactical-more'):null;
  const moreMenu=more?opNode('div','tactical-more-menu'):null;
  if(keys.includes('category')){
    const label=opNode('label','tactical-field','Product Category'),select=opNode('select');select.add(new Option('All','all'));
    for(const group of opOptions.category_groups){
      const opt=opNode('optgroup');opt.label=group.label;opt.append(new Option('All in '+group.label,'group:'+group.key));
      for(const category of group.categories)opt.append(new Option(categoryLabel(category),category));select.append(opt);
    }
    select.value=state.filters.category;select.onchange=()=>update('category',select.value);label.append(select);(state.view==='fulfillment'?moreMenu:holder).append(label);
  }
  if (more) {
    const label=opNode('label','tactical-field','Seller ID'), input=opNode('input');
    input.type='search';input.value=state.filters.seller_search;input.onchange=()=>{input.value=input.value.trim();update('seller_search',input.value);};
    label.append(input);moreMenu.append(label);more.append(opNode('summary','','More Filters'),moreMenu);holder.append(more);
  }
  const reset=opButton('Reset',()=>clearOpFilters(page,state,true));
  if(page==='details'){
    holder.append(opSelect('Outcome',{all:'All',...opOutcomeOptions(state.view)},state.detail_status,value=>{
      state.detail_status=value;state.page_index=1;refreshTactical();
    }));
    const actions=opNode('div','details-toolbar-actions');
    actions.append(opButton('Export CSV',()=>opExport(state)),reset);toolbar.append(actions);
  }else holder.append(reset);
  renderOpFilterChips(page,state);
}
function opQuery(state,extra={},scope='page') {
  const params=overviewParams(state.filters);
  for(const key of ['view','search','detail_status','sort','direction','page_index'])params.set(key,state[key]);
  const controls=state.controls,view=state.view;
  if(currentPage()!=='details'){
    const options={
      fulfillment:{stage:controls['fulfillment-stage'].stage,dimension:controls['stage-ranking'].segment,grain:controls['stage-trend'].grain},
      delivery:{dimension:controls['delivery-analysis'].dimension},
      customers:{dimension:controls['review-ranking'].segment,grain:controls['review-trend'].grain},
      risk:{grain:controls['action-workload'].grain},
    }[view];
    for(const [key,value] of Object.entries(options))params.set(key,value);
    if(scope!=='page')params.set('scope',scope);
  }
  if(state.zone && state.zone!=='all')params.set('zone',state.zone);
  for(const [key,value] of Object.entries(extra))params.set(key==='detail_status'?'scope_status':key,value);
  return params;
}
async function openTacticalPage(page) {
  stopTacticalPlots();
  $('tacticalKpis').replaceChildren();$('tacticalContent').replaceChildren();$('tacticalContext').replaceChildren();
  try {
    opOptions ??= await loadDashboardFilters();
    if(currentPage()!==page)return;
    opFilterBar(page,opModel(page));await refreshTactical();
  }catch(error){if(currentPage()===page)showNotice(error.message,true);}
}
async function refreshTactical({zoneOnly=false}={}) {
  const page=currentPage();if(!opOptions||page==='overview')return;
  const id=++opBusy,state=opModel(page);
  syncOpFilters(page,state);
  renderOpFilterChips(page,state);
  const query=opQuery(state,page==='details'?opDrillContext?.query:{});
  const content=$('tacticalContent');
  const finishes=[];
  if(!zoneOnly){
    showNotice('');
    if(page!=='details')finishes.push(startFilterLoading($('tacticalKpis'),'cards',opKpiSeries[state.view].length));
    finishes.push(startFilterLoading(content,page==='details'?'table':'charts',page==='details'?6:state.view==='risk'?4:5));
  }else{
    finishes.push(startFilterLoading($('tacticalKpis'),'cards',opKpiSeries.risk.length));
    for(const id of ['action-workload','risk-concentration']){
      const panel=content.querySelector(`[data-visual-id="${id}"]`);
      if(panel)finishes.push(startFilterLoading(panel,'scope',1));
    }
  }
  const finish=()=>finishes.forEach(done=>done());
  try{
    if(state.view==='risk'&&!opOptions.risk_period?.start){$('tacticalContent').textContent='Simulation results are unavailable.';showNotice('');return;}
    const path=page==='details'?'order-details':'operations';
    const data=await json(`/api/${path}?${query}`);
    if(id!==opBusy||currentPage()!==page)return;
    finish();
    if(page!=='details'&&String(query)!==String(opQuery(state)))return refreshTactical({zoneOnly});
    $('tacticalContext').replaceChildren();
    if(page==='details')opDetails(data,state);
    else {
      if(state.overviewContext)$('tacticalContext').append(opButton('Back to Logistics Overview',()=>{
        delete state.overviewContext;location.hash='overview';
      }));
      ({fulfillment:opFulfillment,delivery:opPerformance,customers:opReviews,risk:opRisk})[state.view](data,state,zoneOnly);
    }
    showNotice('');
  }catch(error){if(id===opBusy&&currentPage()===page)showNotice(error.message,true);}
  finally{finish();}
}
function opDrill(state,label,query={}) {
  opOptions ??= overviewChoices;
  opDrillContext={from:currentPage(),label,query,filters:structuredClone(state.filters)};
  Object.assign(opModel('details'),{view:state.view,search:'',detail_status:'all',page_index:1,sort:'order_id',direction:'asc'});
  location.hash='details';
}
const opKpiSeries = {
  fulfillment:[['cycle',' days'],['approval',' days'],['processing',' days'],['transit',' days'],['dispatch_rate','%']],
  delivery:[['late_rate','%'],['late',''],['delay',' days'],['severe','']],
  customers:[['score',' points'],['low_rate','%'],['on_time',' points'],['late',' points']],
  risk:[['scored',''],['automated',''],['manual','']],
};
function opCards(cards,data,view) {
  const holder=$('tacticalKpis');
  holder.style.setProperty('--tactical-kpis',cards.length);
  holder.replaceChildren();
  cards.forEach(([label,value,secondary], index) => {
    const [key,unit] = opKpiSeries[view][index];
    const preferred = ['scored','manual'].includes(key) ? 0
      : ['dispatch_rate','score','on_time'].includes(key) || (view === 'customers' && key === 'late') ? 1 : -1;
    const monthly={grain:'month',points:data.kpi_history};
    let mini;
    if(view==='fulfillment'&&key==='dispatch_rate')mini=kpiTrend('area',monthly,key,unit,label);
    if(view==='delivery'){
      if(key==='late')mini=kpiTrend('column',monthly,key,unit,label);
      if(key==='late_rate'||key==='delay')mini=kpiTrend('area',data.kpi_mini_trend,key,unit,label);
      if(key==='severe')mini=kpiDoughnut([
        {name:'Severe',count:data.kpis.severe,color:'#b33f60'},
        {name:'Non-severe',count:data.kpis.late-data.kpis.severe,color:'#8bb6ee'},
      ],'Severity among late orders');
    }
    if(view==='customers'&&key==='score')mini=kpiStars(data.kpis.score);
    if(view==='customers'&&key==='low_rate')mini=kpiTrend('area',data.kpi_mini_trend,key,unit,label);
    holder.append(dashboardKpiCard({label,value,key,unit,preferred,secondary,mini},
      view==='risk'?null:data.kpi_comparison, data.kpi_period));
  });
}
function opPanels(first,second,ratios,keepFirstPanel=false) {
  hideChartTooltip();
  const panels=[],content=$('tacticalContent');
  const retained=keepFirstPanel?content.querySelector('[data-visual-id="observed-risk"]'):null;
  const retainedTitle=retained?.querySelector('h2').textContent;
  stopTacticalPlots(retained);
  if(keepFirstPanel){
    content.lastElementChild.remove();
    content.firstElementChild.lastElementChild.remove();
  }else content.replaceChildren();
  [first,second].forEach((titles,i)=>{
    const reuse=keepFirstPanel&&i===0;
    const row=reuse?content.firstElementChild:opNode('div','tactical-row');
    row.style.setProperty('--tactical-grid',ratios[i].map(x=>`minmax(0,${x}fr)`).join(' '));
    if(reuse)panels.push(row.firstElementChild);
    for(const title of reuse?titles.slice(1):titles){
      if(title===retainedTitle){row.append(retained);panels.push(retained);continue;}
      const panel=opNode('section','logistics-panel tactical-panel');
      const heading=opNode('header','logistics-heading');
      heading.append(opNode('h2','',title));panel.append(heading);row.append(panel);panels.push(panel);
      enableChartInteraction(panel);
    }
    if(!reuse)content.append(row);
  });return panels;
}
function opControl(host,state,id,key,label,options,action){
  const parameters=state.controls[id];
  const control=opSelect(label,options,parameters[key],value=>{parameters[key]=value;action();});
  control.dataset.controlId=id;
  control.dataset.scope=host.classList.contains('chart-group-heading')?'shared':'visual';
  host.append(control);
}
function opLocal(panel,state,id,key,label,options,action){
  panel.dataset.visualId=id;
  opControl(panel.querySelector('.logistics-heading'),state,id,key,label,options,action);
}
function opGroup(panels,id,title,ratios){
  const row=panels[0].parentElement,group=opNode('section','chart-group');
  group.dataset.groupId=id;
  const heading=opNode('header','chart-group-heading'),name=opNode('h2','',title);
  name.id=id+'-title';group.setAttribute('aria-labelledby',name.id);heading.append(name);
  const charts=opNode('div','tactical-row');
  charts.style.setProperty('--tactical-grid',ratios.map(ratio=>`minmax(0,${ratio}fr)`).join(' '));
  row.insertBefore(group,panels[0]);
  group.append(heading,charts);charts.append(...panels);
  return heading;
}
function opRedraw(panel,draw){
  chartInteractions.get(panel)?.reset();
  panel.querySelectorAll('.tactical-svg').forEach(svg=>opPlotObserver.unobserve(svg));
  for(const child of [...panel.children])if(!child.matches('.logistics-heading,.filter-skeleton'))child.remove();
  draw();
}
const scopedRequests=new WeakMap();
async function opScoped(state,scope,host,draw){
  const request={},page=currentPage(),generation=opBusy;
  scopedRequests.set(host,request);
  const finish=startFilterLoading(host,'scope',host.classList.contains('chart-group')?host.querySelectorAll('.tactical-panel').length:1);
  try{
    const stage=state.controls['fulfillment-stage'].stage;
    const data=await json('/api/operations?'+opQuery(state,{},scope));
    const stageStillCurrent=scope!=='stage-ranking'||stage===state.controls['fulfillment-stage'].stage;
    if(scopedRequests.get(host)===request&&host.isConnected&&page===currentPage()&&generation===opBusy&&stageStillCurrent){finish();draw(data);}
  }catch(error){
    if(scopedRequests.get(host)===request&&host.isConnected&&page===currentPage()&&generation===opBusy)showNotice(error.message,true);
  }finally{
    finish();
  }
}
function opPeriodLabel(period,grain){
  if(grain==='year')return period.slice(0,4);
  if(grain==='quarter')return 'Q'+Math.ceil(Number(period.slice(5,7))/3)+' '+period.slice(0,4);
  if(grain==='month')return monthLabel(Number(period.slice(0,7).replace('-','')));
  return period.slice(5);
}
function opPeriodKeys(start,end,grain){
  const keys=[],cursor=new Date(start+'T00:00:00Z');
  const months={month:1,quarter:3,year:12}[grain];
  if(months)cursor.setUTCMonth(Math.floor(cursor.getUTCMonth()/months)*months,1);
  while(cursor.toISOString().slice(0,10)<=end){
    keys.push(cursor.toISOString().slice(0,10));
    if(months)cursor.setUTCMonth(cursor.getUTCMonth()+months);
    else cursor.setUTCDate(cursor.getUTCDate()+(grain==='week'?7:1));
  }
  return keys;
}
function opLegend(panel,labels,colors=opColors){
  const legend=opNode('div','tactical-legend');
  labels.forEach((label,i)=>{const item=opNode('span','',label),mark=opNode('i');mark.style.background=colors[i];item.prepend(mark);legend.append(chartLegend(item,'series-'+i,label));});
  panel.append(legend);
}
function opEmpty(panel,text='No matching data.'){panel.append(opNode('p','logistics-empty',text));}
function opText(svg,x,y,text,anchor='start'){const n=svgElement('text',{x,y,'text-anchor':anchor});n.textContent=text;svg.append(n);return n;}
function opTarget(node,label,action,key,series=''){
  if(action){node.setAttribute('tabindex','0');node.setAttribute('aria-label',label);node.setAttribute('role','button');node.classList.add('tactical-hit');
    node.addEventListener('click',action);node.addEventListener('keydown',e=>{if(['Enter',' '].includes(e.key)){e.preventDefault();action();}});}
  else node.setAttribute('role','img');
  return chartTarget(node,key,label,series);
}
const opPlotDrawers = new WeakMap();
const opPlotObserver = new ResizeObserver(entries => {
  for (const {target, contentRect} of entries) {
    if (!target.isConnected) {opPlotObserver.unobserve(target); continue;}
    if (contentRect.width && contentRect.height) opPlotDrawers.get(target)(contentRect.width, contentRect.height);
  }
});
function opResponsivePlot(panel, label, draw, viewHeight = 166) {
  const svg = svgElement('svg', {class:'tactical-svg','aria-label':label});
  opPlotDrawers.set(svg, (width, height) => {
    const chartWidth = Math.round(width * viewHeight / height);
    chartInteractions.get(panel.closest('.logistics-panel'))?.reset();
    svg.replaceChildren();
    svg.setAttribute('viewBox', '0 0 ' + chartWidth + ' ' + viewHeight);
    draw(svg, chartWidth);
  });
  panel.append(svg);
  opPlotObserver.observe(svg);
}
function stopTacticalPlots(retained=null) {
  $('tacticalContent').querySelectorAll('.tactical-svg').forEach(svg=>{
    if(!retained?.contains(svg))opPlotObserver.unobserve(svg);
  });
}
function opPlot(panel,labels,series,{max,rightMax,rightUnit='',tooltipLabels}={}){
  if(!labels.length||!series.some(s=>s.values.some(v=>v!=null)))return opEmpty(panel);
  opLegend(panel,series.map(s=>s.name),series.map((s,i)=>s.color||opColors[i]));
  opResponsivePlot(panel, panel.querySelector('h2').textContent, (svg, width) => {
  const right=width-(rightMax?45:16),left=43,top=14,bottom=134,step=(right-left)/labels.length;
  const stacks=labels.map((_,i)=>series.filter(s=>s.type==='stack').reduce((sum,s)=>sum+(s.values[i]||0),0));
  const ceiling=max??Math.max(1,...stacks,...series.filter(s=>!s.right).flatMap(s=>s.values));
  const x=i=>left+step*(i+.5),y=(value,scale)=>bottom-(bottom-top)*value/scale;
  for(let i=0;i<=4;i++){
    const f=1-i/4,ty=y(f*ceiling,ceiling);svg.append(svgElement('line',{x1:left,x2:right,y1:ty,y2:ty,class:'logistics-gridline'}));
    opText(svg,left-4,ty+3,decimal(ceiling*f,ceiling<10?1:0),'end');
    if(rightMax)opText(svg,right+4,ty+3,decimal(rightMax*f,rightMax<10?1:0)+rightUnit);
  }
  const ticks=tooltipLabels?Math.max(2,Math.floor((right-left)/61)):12;
  labels.forEach((l,i)=>{
    if(i%Math.ceil(labels.length/ticks)===0)
      chartMark(opText(svg,x(i),151,l,'middle'),series.map((_,j)=>`point-${j}-${i}`).join(' '));
  });
  const offsets=labels.map(()=>0);
  series.forEach((s,j)=>{
    const color=s.color||opColors[j],scale=s.right?rightMax:ceiling;
    const seriesKey='series-'+j;
    s.values.forEach((v,i)=>{
      if(v==null)return;
      const key=`point-${j}-${i}`;
      const description=(tooltipLabels?.[i]||labels[i])+' · '+s.name+': '+decimal(v,s.digits||0)+(s.unit||'')+(s.details?.[i]?' · '+s.details[i]:'');
      if(s.type==='line'){
        if(s.values[i-1]!=null){
          const line=svgElement('line',{x1:x(i-1),x2:x(i),y1:y(s.values[i-1],scale),y2:y(v,scale),stroke:color,'stroke-width':2.2,tabindex:-1});
          chartMark(line,`point-${j}-${i-1} ${key}`,seriesKey);
          svg.append(chartTarget(line,key,description,seriesKey,false));
        }
        svg.append(opTarget(svgElement('circle',{cx:x(i),cy:y(v,scale),r:3.4,fill:color}),description,s.click&&(()=>s.click(i)),key,seriesKey));
      }else if(v>0){
        const offset=s.type==='stack'?offsets[i]:0;
        svg.append(opTarget(svgElement('rect',{x:x(i)-step*.28,y:y(v+offset,scale),width:step*.56,height:y(offset,scale)-y(v+offset,scale),fill:s.colors?.[i]||color}),
          description,s.click&&(()=>s.click(i)),key,seriesKey));
        if(s.type==='stack')offsets[i]+=v;
      }
      if(s.valueLabels){
        const label=opText(svg,x(i),y(v,scale)-5,decimal(v,s.digits||0)+(s.unit||''),'middle');
        label.classList.add('chart-value-label');
        chartMark(label,key,seriesKey);
      }
    });
  });
  });
}
function opBins(rows,labels,key='orders'){const lookup=new Map(rows.map(r=>[r.bin,r[key]]));return labels.map((_,i)=>lookup.get(i)??(key==='orders'?0:null));}
function opBars(panel,entries,format,onClick){
  if(!entries.length)return opEmpty(panel);
  const max=Math.max(1,...entries.map(x=>x.value));
  for(const [index,entry] of entries.entries()){
    const row=onClick?opButton('',()=>onClick(entry),'tactical-bar'):opNode('div','tactical-bar tactical-static');
    const track=opNode('span','tactical-track'),fill=opNode('i');
    chartTarget(row,'bar-'+index,entry.label+' · '+format(entry.value));fill.style.width=100*entry.value/max+'%';track.append(fill);
    if(entry.color)fill.style.backgroundColor=entry.color;
    row.append(opNode('span','',entry.title||opLabel(entry.label)),track,opNode('strong','',format(entry.value)));panel.append(row);
  }
}
function opStack(panel,rows,labels,colors,onClick,normalize=true){
  opLegend(panel,labels,colors);
  const max=Math.max(1,...rows.map(r=>r.values.reduce((s,v)=>s+v,0)));
  for(const [index,row] of rows.entries()){
    const shell=opNode('div','tactical-stack-row'),stack=opNode('div','tactical-stack'),total=row.values.reduce((s,v)=>s+v,0);
    shell.append(chartMark(opNode('span','',row.label),row.values.map((_,i)=>`stack-${index}-${i}`).join(' ')),stack);
    if(!total)stack.textContent='No data';
    row.values.forEach((v,i)=>{
      if(!v)return;
      const share=100*v/(normalize?total:max),title=row.label+' · '+labels[i]+': '+(normalize?number(v)+' orders · '+opPct(share):opDays(v));
      const value=share>=18?(normalize?opPct(share):decimal(v,1)):'';
      const part=onClick?opButton(value,()=>onClick(row,i),'tactical-piece'):opNode('span','tactical-piece',value);
      chartTarget(part,`stack-${index}-${i}`,title,'series-'+i);part.style.width=share+'%';part.style.background=colors[i];stack.append(part);
    });panel.append(shell);
  }
}
function opPareto(panel,rows,key,drill){
  const top=rows.slice(0,6),total=rows.reduce((s,r)=>s+r[key],0);if(!total)return opEmpty(panel);
  let running=0;
  opPlot(panel,top.map(r=>opLabel(r.label).slice(0,12)),[
    {name:'Orders',type:'bar',values:top.map(r=>r[key]),click:i=>drill(top[i])},
    {name:'Cumulative % across all segments',type:'line',right:true,unit:'%',values:top.map(r=>100*(running+=r[key])/total)}
  ],{rightMax:100,rightUnit:'%'});
}
function opTable(headers,data){
  const table=opNode('table','tactical-matrix'),head=opNode('thead'),header=opNode('tr'),body=opNode('tbody');
  headers.forEach(value=>header.append(opNode('th','',value)));head.append(header);table.append(head,body);
  data.forEach(record=>{const row=opNode('tr');for(const value of record){const cell=opNode('td');if(value instanceof Node)cell.append(value);else cell.textContent=value;row.append(cell);}body.append(row);});
  return table;
}
function opScatter(panel, groups, baseline, action) {
  if (!groups.length || baseline == null) return opEmpty(panel);
  const median=[...groups].sort((a,b)=>a.orders-b.orders)[Math.floor(groups.length/2)].orders;
  const maxX=Math.max(...groups.map(row=>row.orders),1),maxY=Math.max(...groups.map(row=>row.late_rate),1);
  opResponsivePlot(panel, 'Order volume and late rate by segment', (svg, width) => {
  const right = width - 18;
  const x=v=>40+v/maxX*(right-40),y=v=>137-v/maxY*112;
  svg.append(svgElement('path',{d:'M40 25V137H'+right,fill:'none',stroke:'#8aa3c5'}));
  svg.append(svgElement('line',{x1:x(median),x2:x(median),y1:25,y2:137,stroke:'#7291bb','stroke-dasharray':'3 3'}));
  svg.append(svgElement('line',{x1:40,x2:right,y1:y(baseline),y2:y(baseline),stroke:'#7291bb','stroke-dasharray':'3 3'}));
  opText(svg,40,13,'Late rate (%)');opText(svg,right,164,'Orders','end');
  opText(svg,36,28,decimal(maxY,0)+'%','end');opText(svg,36,140,'0%','end');
  opText(svg,right,151,number(maxX),'end');
  for(const [index,row] of groups.entries()){
    const label=row.label+' · '+number(row.orders)+' orders · '+opPct(row.late_rate)+' late';
    svg.append(opTarget(svgElement('circle',{cx:x(row.orders),cy:y(row.late_rate),r:4.5,
      fill:row.late_rate>baseline&&row.orders>=median?'#a44866':'#2d68cb',opacity:.8}),label,()=>action(row),'segment-'+index));
  }
  });
  panel.append(opNode('p','tactical-note','Reference lines: overall late rate and median segment order volume.'));
}
function opWaterfall(panel,k,state){
  const labels=[...Object.values(opStages),'Cycle time'];
  const values=[k.approval,k.processing,k.transit,k.cycle];
  opResponsivePlot(panel,'Average fulfillment stages in days', (svg,width)=>{
    const bottom=130, step=(width-34)/4, ceiling=Math.max(k.cycle,0.01)*1.16;
    const y=value=>bottom-value/ceiling*110;
    let total=0;
    values.forEach((value,i)=>{
      const start=i===3?0:total, end=start+value, x=17+i*step;
      if(i<3)svg.append(svgElement('line',{x1:x+step*.8,x2:x+step*1.2,y1:y(end),y2:y(end),class:'logistics-gridline'}));
      svg.append(opTarget(svgElement('rect',{x:x+step*.2,y:y(end),width:step*.6,height:Math.max(1,y(start)-y(end)),fill:opColors[i]}),
        labels[i]+' · '+opDays(value),()=>opDrill(state,'Cycle breakdown',{complete_cycle:1}),'stage-'+i));
      chartMark(opText(svg,x+step/2,y(end)-5,decimal(value,1)+' d','middle'),'stage-'+i);
      chartMark(opText(svg,x+step/2,148,labels[i],'middle'),'stage-'+i);
      total=end;
    });
  });
}
function opFulfillment(data,state){
  const k=data.kpis;
  opCards([['Average Order Fulfillment Cycle Time',opDays(k.cycle)],['Average Order Approval Time',opDays(k.approval)],
    ['Average Seller Processing Time',opDays(k.processing)],['Average Transit Time',opDays(k.transit)],
    ['On-time Dispatch Rate',opPct(k.dispatch_rate)]],data,'fulfillment');
  const [breakdown,trend,distribution,segments,matrix]=opPanels(['Fulfillment Stage Breakdown','Stage Lead Time Trend'],
    ['Stage Duration Distribution','Stage Performance by Segment','Dispatch–Delivery Compliance'],[[35,65],[70,30]]);
  const stageHeading=opGroup([distribution,segments],'fulfillment-stage','Stage Performance',[43,57]);
  if(k.cycle==null)opEmpty(breakdown);
  else opWaterfall(breakdown,k,state);
  breakdown.append(opNode('p','tactical-note','All three stages use the same orders with complete timestamps.'));
  const drawTrend=rows=>opRedraw(trend,()=>{
    const grain=state.controls['stage-trend'].grain;
    const periods=opPeriodKeys(state.filters.start,state.filters.end,grain),byPeriod=new Map(rows.map(r=>[r.period,r]));
    opPlot(trend,periods.map(p=>opPeriodLabel(p,grain)),Object.entries(opStages).map(([key,name])=>
      ({name:name+' (days)',type:'line',values:periods.map(p=>byPeriod.get(p)?.[key]??null),digits:1})),
      {tooltipLabels:periods.map(p=>grain==='day'?p:opPeriodLabel(p,grain))});
  });
  opLocal(trend,state,'stage-trend','grain','Time granularity',trendGrains,
    ()=>opScoped(state,'stage-trend',trend,payload=>drawTrend(payload.trend)));
  const bins=['<1','1–<3','3–<7','7–<14','14+'];
  const drawDistribution=rows=>opRedraw(distribution,()=>{
    const stage=state.controls['fulfillment-stage'].stage;
    opPlot(distribution,bins,[{name:opStages[stage]+' duration (days)',type:'bar',values:opBins(rows,bins),
      click:i=>opDrill(state,opStages[stage]+' · '+bins[i]+' days',{stage_bin:i,stage})}]);
  });
  const drawRanking=rows=>opRedraw(segments,()=>{
    const stage=state.controls['fulfillment-stage'].stage,dimension=state.controls['stage-ranking'].segment;
    segments.querySelector('h2').textContent=opStages[stage]+' Performance by Segment';
    opBars(segments,rows.slice(0,6).map(row=>({...row,title:dimension==='seller'?row.label.slice(0,9):null})),opDays,
      row=>opDrill(state,opStages[stage]+' · '+row.label,{dimension,segment:row.label,complete_cycle:1}));
  });
  opLocal(segments,state,'stage-ranking','segment','Segment',{seller_state:opDims.seller_state,seller:opDims.seller,category:opDims.category},
    ()=>opScoped(state,'stage-ranking',segments,payload=>drawRanking(payload.segments)));
  opControl(stageHeading,state,'fulfillment-stage','stage','Stage',opStages,()=>{
    const dimension=state.controls['stage-ranking'].segment;
    opScoped(state,'stage',stageHeading.parentElement,payload=>{
      drawDistribution(payload.distribution);
      if(dimension===state.controls['stage-ranking'].segment)drawRanking(payload.segments);
    });
  });
  drawTrend(data.trend);drawDistribution(data.distribution);drawRanking(data.segments);
  const compliance=opTable(['Dispatch','Delivered on time','Late'],[true,false].map(dispatch=>[dispatch?'On time':'Late',
    ...['on_time','late'].map(outcome=>{
      const count=data.matrix.find(r=>r.dispatch_on_time===dispatch&&r.delivery_outcome===outcome)?.orders||0;
      const total=data.matrix.filter(r=>r.dispatch_on_time===dispatch).reduce((sum,r)=>sum+r.orders,0);
      const button=opButton(number(count)+' ('+opPct(opRatio(count,total))+')',()=>opDrill(state,'Dispatch and delivery compliance',{detail_status:String(dispatch),delivery_outcome:outcome}),'tactical-cell');
      button.disabled=!count;return button;
    })]));
  [...compliance.tBodies[0].rows].forEach((row,index)=>{
    const prefix='dispatch-'+index;
    chartMark(row.cells[0],prefix+'-1 '+prefix+'-2');
    for(let column=1;column<row.cells.length;column++){
      const cell=row.cells[column],button=cell.querySelector('button'),key=prefix+'-'+column;
      const description='Dispatch '+row.cells[0].textContent.toLowerCase()+' · '+compliance.tHead.rows[0].cells[column].textContent+': '+cell.textContent;
      chartTarget(cell,key,description);
      if(!button.disabled)chartTarget(button,key,description,'',false);
    }
  });
  [...compliance.tHead.rows[0].cells].slice(1).forEach((cell,index)=>chartMark(cell,`dispatch-0-${index+1} dispatch-1-${index+1}`));
  matrix.append(compliance);
  matrix.append(opNode('p','tactical-note','Percentages are within each dispatch group. Carrier handoff is compared with the earliest item deadline.'));

}
function opPerformance(data,state){
  const k=data.kpis;
  opCards([['Late Delivery Rate',opPct(k.late_rate)],['Late Orders',number(k.late)],['Average Delivery Delay',opDays(k.delay)],
    ['Severe Late Orders',number(k.severe)]],data,'delivery');
  const [pareto,scatter,severity,origins,distance]=opPanels(['Late Order Concentration','Order Volume vs. Late Rate','Delay Severity by Segment'],
    ['Origin–Destination Performance','Delivery Performance by Distance'],[[100],[55,45]]);
  const analysisHeading=opGroup([pareto,scatter,severity],'delivery-analysis','Late Order Analysis',[35,35,30]);
  const drawAnalysis=segments=>{
    const dimension=state.controls['delivery-analysis'].dimension;
    const drill=row=>opDrill(state,'Late · '+row.label,{dimension,segment:row.label,detail_status:'late'});
    opRedraw(pareto,()=>opPareto(pareto,segments.filter(r=>r.late),'late',drill));
    opRedraw(scatter,()=>opScatter(scatter,segments,k.late_rate,
      row=>opDrill(state,'Segment · '+row.label,{dimension,segment:row.label})));
    const groups=segments.filter(r=>r.late).slice(0,4);
    opRedraw(severity,()=>{
      if(!groups.length){opEmpty(severity);return;}
      opStack(severity,groups.map(r=>({label:dimension==='seller'?r.label.slice(0,9):opLabel(r.label),
        key:r.label,values:opBands.map(key=>r[key])})),opBandNames,opColors,
        (row,i)=>opDrill(state,row.key+' · '+opBandNames[i],{dimension,segment:row.key,band:opBands[i]}));
    });
  };
  opControl(analysisHeading,state,'delivery-analysis','dimension','Analysis dimension',opDims,
    ()=>opScoped(state,'analysis',analysisHeading.parentElement,payload=>drawAnalysis(payload.segments)));
  drawAnalysis(data.segments);
  const drawOrigins=()=>opRedraw(origins,()=>{
    const metric=state.controls['origin-ranking'].metric;
    const sorted=[...data.origins].filter(r=>r[metric]!=null).sort((a,b)=>b[metric]-a[metric]);
  const routes=opTable(['Seller → Customer','Orders','Late orders','Late rate'],sorted.slice(0,6).map(r=>
    [opButton(r.origin+' → '+r.destination,()=>opDrill(state,r.origin+' → '+r.destination,{origin:r.origin,destination:r.destination})),
      number(r.orders),number(r.late),opPct(r.late_rate)]));
  [...routes.tBodies[0].rows].forEach((row,index)=>{
    const r=sorted[index],key='route-'+index;
    const description=r.origin+' → '+r.destination+' · '+number(r.orders)+' orders · '+number(r.late)+' late · '+opPct(r.late_rate);
    chartTarget(row,key,description);
    chartTarget(row.querySelector('button'),key,description,'',false);
  });
  origins.append(routes);
  origins.append(opNode('p','tactical-note','Seller and customer state pairing.'));
  });
  opLocal(origins,state,'origin-ranking','metric','Rank by',{late:'Late orders',late_rate:'Late rate'},drawOrigins);
  drawOrigins();
  const bins=['<100','100–299','300–599','600–999','1000+'];
  const drawDistance=()=>opRedraw(distance,()=>{
    const metric=state.controls['distance-performance'].metric,isRate=metric==='late_rate';
    opPlot(distance,bins,[{name:isRate?'Late rate (%)':'Actual lead time (days)',type:'bar',
      values:opBins(data.distances,bins,metric),digits:1,unit:isRate?'%':' days',
      details:opBins(data.distances,bins,'delivered').map(v=>number(v||0)+' eligible deliveries')}]);
    distance.append(opNode('p','tactical-note','Straight-line distance (km).'));
  });
  opLocal(distance,state,'distance-performance','metric','Metric',{late_rate:'Late rate',lead:'Actual lead time'},drawDistance);
  drawDistance();
}
function opReviews(data,state){
  const k=data.kpis,score=x=>x==null?'—':decimal(x,2)+'/5';
  opCards([['Average Review Score',score(k.score)],['Low Rating Rate (1–2 Stars)',opPct(k.low_rate)],
    ['On-time Delivery Review Score',score(k.on_time),{label:'Reviewed orders',value:number(k.reviewed_on_time)}],
    ['Late Delivery Review Score',score(k.late),{label:'Reviewed orders',value:number(k.reviewed_late)}]],data,'customers');
  const [trend,severity,ratings,concentration]=opPanels(['Review Trend by Delivery Outcome','Review Performance by Delay Severity'],
    ['Rating Distribution by Delivery Outcome','Low Ratings Among Late Orders'],[[100],[45,55]]);
  const reviewHeading=opGroup([trend,severity],'review-analysis','Review Performance',[60,40]);
  let trendRows=data.trend;
  const drawTrend=()=>opRedraw(trend,()=>{
    const metric=state.controls['review-analysis'].metric,grain=state.controls['review-trend'].grain;
    const isScore=metric==='score';
    trend.querySelector('h2').textContent=isScore?'Review Score Trend by Delivery Outcome':'Low Rating Rate Trend by Delivery Outcome';
    const periods=opPeriodKeys(state.filters.start,state.filters.end,grain);
    const values=new Map(trendRows.map(row=>[row.period+'|'+row.delivery_outcome,row[metric]]));
    opPlot(trend,periods.map(period=>opPeriodLabel(period,grain)),Object.entries(opOutcomes).map(([key,name])=>({name,type:'line',
      values:periods.map(p=>values.get(p+'|'+key)??null),digits:2,
      unit:isScore?' points':'%'})),{max:isScore?5:100,tooltipLabels:periods.map(p=>grain==='day'?p:opPeriodLabel(p,grain))});
  });
  opLocal(trend,state,'review-trend','grain','Time granularity',trendGrains,
    ()=>opScoped(state,'review-trend',trend,payload=>{trendRows=payload.trend;drawTrend();}));
  opStack(ratings,Object.entries(opOutcomes).map(([key,label])=>({label,key,values:[1,2,3,4,5].map(rating=>
    data.distribution.find(r=>r.delivery_outcome===key&&r.rating===rating)?.orders||0)})),['1','>1–2','>2–3','>3–4','>4–5'],opColors,
    (row,i)=>opDrill(state,row.label+' · Rating band '+(i+1),{detail_status:row.key,rating:i+1}));
  const keys=['on_time',...opBands];
  const drawSeverity=()=>opRedraw(severity,()=>{
    const metric=state.controls['review-analysis'].metric,isScore=metric==='score';
    severity.querySelector('h2').textContent=isScore?'Review Score by Delay Severity':'Low Rating Rate by Delay Severity';
    opPlot(severity,['On time',...opBandNames],[{name:isScore?'Average rating out of 5':'Low rating rate (%)',type:'bar',digits:2,
      unit:isScore?' points':'%',values:keys.map(key=>data.severity.find(r=>r.label===key)?.[metric]??null),
      click:i=>opDrill(state,'Ratings by delay severity',{band:keys[i]})}],{max:isScore?5:100});
  });
  opControl(reviewHeading,state,'review-analysis','metric','Review metric',{score:'Average review score',low_rate:'Low rating rate'},
    ()=>{drawTrend();drawSeverity();});
  const drawRanking=rows=>opRedraw(concentration,()=>{
    const dimension=state.controls['review-ranking'].segment;
    opBars(concentration,rows.filter(r=>r.low>0).slice(0,6).map(r=>({...r,value:r.low})),number,
      row=>opDrill(state,'Rated 1–2 stars · '+row.label,{low:1,dimension,segment:row.label,detail_status:'late'}));
  });
  opLocal(concentration,state,'review-ranking','segment','Segment',{customer_state:opDims.customer_state,category:opDims.category},
    ()=>opScoped(state,'review-ranking',concentration,payload=>drawRanking(payload.segments)));
  drawTrend();drawSeverity();drawRanking(data.segments);
}
function opRisk(data,state,keepZonePanel=false){
  const k=data.kpis;
  const labeled=data.observed.filter(row=>state.zone==='all'||row.label===state.zone).reduce((sum,row)=>sum+row.labeled,0);
  opCards([['Scored Orders',number(k.scored),{label:'Observed outcomes',value:number(labeled)}],
    ['Automated Reminder Orders',number(k.automated),{label:'Yellow-zone share',value:opPct(opRatio(k.yellow,k.scored))}],
    ['Manual Review Orders',number(k.manual),{label:'Red-zone share',value:opPct(opRatio(k.high,k.scored))}]],data,'risk');
  const hasObserved=data.observed.some(row=>row.labeled>0);
  const lower=['Risk Concentration by Segment'];
  if(hasObserved)lower.push('Observed Late Rate by Risk Zone');
  if(data.shap.length)lower.push('Model Feature Importance');
  const [zones,weekly,segments,...optional]=opPanels(['Risk Zone Distribution','Action Workload'],lower,
    [[43,57],lower.length===3?[35,35,30]:lower.length===2?[50,50]:[100]],keepZonePanel);
  const keys=Object.keys(riskColors),colors=Object.values(riskColors);
  const zoneRows=keys.map(key=>data.zones.find(r=>r.label===key));
  const counts=zoneRows.map(row=>row?.orders||0);
  const total=counts.reduce((sum,count)=>sum+count,0);
  const selected=state.zone==='all'?{}:{detail_status:state.zone};
  if(!total)opEmpty(zones);
  else if(!keepZonePanel){
    const body=opNode('div','tactical-doughnut');
    const plot=svgElement('svg',{viewBox:'0 0 120 120',role:'group','aria-label':'Risk zone distribution'});
    const legend=opNode('div','tactical-zone-legend');
    let offset=0;
    keys.forEach((key,i)=>{
      const share=100*counts[i]/total;
      const actions=(zoneRows[i]?.actions||[]).filter(Boolean).map(action=>opZones[action]||action).join(' / ')||'—';
      const count=number(counts[i])+' orders · '+opPct(share);
      const label=opZones[key]+' · '+count+' · '+actions;
      const choose=()=>{state.zone=state.zone===key?'all':key;refreshTactical({zoneOnly:true});};
      const button=opButton('',choose);
      const swatch=opNode('i');
      swatch.style.backgroundColor=colors[i];
      swatch.setAttribute('aria-hidden','true');
      const copy=opNode('span','risk-legend-copy');
      copy.append(opNode('strong','',opZones[key]+' Zone'),opNode('span','',count),opNode('span','',actions));
      button.append(swatch,copy);
      button.disabled=!counts[i];button.dataset.zone=key;legend.append(chartLegend(button,key,label));
      if(share>0)plot.append(opTarget(svgElement('circle',{class:'tactical-zone-slice',cx:60,cy:60,r:42,fill:'none',stroke:colors[i],
        'stroke-width':18,pathLength:100,'stroke-dasharray':share+' '+(100-share),'stroke-dashoffset':-offset,
        transform:'rotate(-90 60 60)','data-zone':key}),label,choose,key,key));
      offset+=share;
    });
    opText(plot,60,63,number(total),'middle');
    body.append(plot,legend);zones.append(body);
    const details=opButton('View selected orders',()=>{
      const zone=details.dataset.selectedZone;
      opDrill(state,opZones[zone]+' zone',{detail_status:zone});
    },'logistics-link tactical-zone-details');
    zones.append(details);
  }
  if(total){
    zones.querySelectorAll('[data-zone]').forEach(node=>{
      const active=node.dataset.zone===state.zone;
      node.setAttribute('aria-pressed',String(active));
      if(node.tagName==='circle')node.setAttribute('opacity',state.zone==='all'||active?'1':'.32');
    });
    const details=zones.querySelector('.tactical-zone-details');
    details.dataset.selectedZone=state.zone;
    details.disabled=state.zone==='all';
  }
  const drawWorkload=rows=>opRedraw(weekly,()=>{
    const grain=state.controls['action-workload'].grain;
    if(!rows.length){opEmpty(weekly);return;}
    const periods=opPeriodKeys(rows[0].period,rows.at(-1).period,grain);
    const values=new Map(rows.map(row=>[row.period+'|'+row.label,row.orders]));
    opPlot(weekly,periods.map(period=>opPeriodLabel(period,grain)),['none','automated_message','manual_call'].map(key=>
      ({name:opZones[key],color:riskActions[key],type:'stack',values:periods.map(period=>values.get(period+'|'+key)||0),
        click:i=>opDrill(state,opPeriodLabel(periods[i],grain)+' · '+opZones[key],
          {...selected,workload_period:periods[i],workload_grain:grain,action:key})})),
      {tooltipLabels:periods.map(p=>grain==='week'?'Week of '+p:grain==='day'?p:opPeriodLabel(p,grain))});
  });
  opLocal(weekly,state,'action-workload','grain','Time granularity',{...trendGrains,week:'Weekly'},
    ()=>opScoped(state,'workload',weekly,payload=>drawWorkload(payload.workload)));
  drawWorkload(data.workload);
  const drawConcentration=()=>opRedraw(segments,()=>{
    const dimension=state.controls['risk-concentration'].segment;
    const source=dimension==='category'?data.categories:data.segments;
    const all=state.zone==='all';
    const ranked=source.map(r=>({...r,value:all?r.high:r.review,color:riskColors.red})).filter(r=>r.value>0)
      .sort((a,b)=>b.value-a.value).slice(0,6);
    segments.append(opNode('p','tactical-note',all?'Red-zone orders':'Orders flagged for follow-up in '+opZones[state.zone]));
    opBars(segments,ranked,number,row=>opDrill(state,'Risk priority · '+row.label,
      {dimension,segment:row.label,...(all?{detail_status:'red'}:{...selected,review:1})}));
  });
  opLocal(segments,state,'risk-concentration','segment','Segment',{customer_state:'State',category:'Category'},drawConcentration);
  drawConcentration();
  if(hasObserved){
    const observed=optional.shift(), matches=keys.map(key=>data.observed.find(r=>r.label===key));
    if(!observed.dataset.visualId){
      observed.dataset.visualId='observed-risk';
      opPlot(observed,keys.map(key=>opZones[key]),[{name:'Observed late rate (%)',type:'bar',colors,
        values:matches.map(row=>row?opRatio(row.late,row.labeled):null),digits:1,unit:'%',valueLabels:true,
        details:matches.map(row=>row?number(row.late)+' late / '+number(row.labeled)+' matched deliveries':'')}]);
      observed.append(opNode('p','tactical-note','Observed outcomes among scored orders with valid delivery labels.'));
    }
  }
  if(data.shap.length){
    const [shap]=optional;
    shap.append(opNode('p','tactical-note','Mean absolute SHAP in log-odds for the selected period.'));
    opBars(shap,data.shap,value=>decimal(value,3));
  }
}

const opColumns={order_id:'Order ID',customer_state:'State',purchase_date:'Purchase Date',promised_date:'Promised Date',
  delivered_date:'Delivered Date',actual_delivery_days:'Lead Time',delay_days:'Delay Days',delivery_outcome:'Delivery Outcome',
  seller_id:'Seller',approval_days:'Approval Time',seller_preparation_days:'Processing Time',carrier_transit_days:'Transit Time',
  dispatch_on_time:'Dispatch Status',review_score_mean:'Review Score',comment:'Review Comment',delay_score:'Risk Score',
  risk_zone:'Risk Zone',predicted_delivery_days:'Predicted Lead Time',recommended_action:'Recommended Action'};
const opZoneTone={green:'good',yellow:'warning',red:'bad'};
const opActionTone={none:'good',automated_message:'warning',manual_call:'bad'};

function opDetailTone(field,record){
  const value=record[field];
  if(value==null)return null;
  if(field==='delivery_outcome')return {on_time:'good',late:'bad'}[value];
  if(field==='dispatch_on_time')return value?'good':'bad';
  if(field==='risk_zone'||field==='delay_score')return opZoneTone[record.risk_zone];
  if(field==='recommended_action')return opActionTone[value];
  if(field==='review_score_mean'&&value<=2)return 'bad';
  return null;
}

function opFormat(field,value){
  if(value==null)return '—';
  if(field==='delivery_outcome')return opOutcomes[value]||value;
  if(field==='dispatch_on_time')return value?'On time':'Late';
  if(field==='recommended_action'||field==='risk_zone')return opZones[value]||value;
  if(typeof value==='number')return decimal(field==='delay_days'?Math.max(0,value):value,field==='delay_score'?3:2);
  return String(value);
}
function opDetails(data,state){
  const content=$('tacticalContent'),context=$('tacticalContext'),table=opTable(data.columns.map(field=>opColumns[field]),[]);
  content.replaceChildren();$('tacticalKpis').replaceChildren();
  if(opDrillContext){
    if(opDrillContext.label)context.append(opNode('strong','',opDrillContext.label));
    context.append(opButton('Back',()=>{const from=opDrillContext.from;opDrillContext=null;location.hash=from;}));
    if(opDrillContext.label)context.append(opButton('Clear context',()=>{
      opDrillContext.query={};opDrillContext.label='';state.page_index=1;refreshTactical();
    }));
  }
  table.querySelectorAll('th').forEach((th,i)=>{
    const field=data.columns[i],selected=state.sort===field;
    if(selected)th.setAttribute('aria-sort',state.direction==='asc'?'ascending':'descending');
    const sort=opButton(opColumns[field],
      ()=>{state.direction=selected&&state.direction==='asc'?'desc':'asc';state.sort=field;state.page_index=1;refreshTactical();},'tactical-sort');
    if(selected){
      const arrow=opNode('span','',state.direction==='asc'?'↑':'↓');
      arrow.setAttribute('aria-hidden','true');
      sort.append(arrow);
    }
    th.replaceChildren(sort);
  });
  for(const record of data.rows){
    const row=opNode('tr');
    for(const field of data.columns){
      const v=record[field],text=opFormat(field,v),tone=opDetailTone(field,record);
      const td=opNode('td',field==='comment'?'tactical-comment':'');
      if(tone){
        td.append(opNode('span','tactical-badge tactical-tone-'+tone,text));
      }else if(field==='order_id'){
        const inspect=opButton(text,()=>openOrderInspection(v),'logistics-link inspection-order-link');
        inspect.setAttribute('aria-label','Inspect order '+text);
        td.append(inspect);
      }else td.textContent=text;
      if(field==='delay_score'&&tone)td.title='Ranked risk score · Color follows the assigned '+opZones[record.risk_zone]+' zone';
      if(field==='comment'&&v)td.title=v;row.append(td);
    }table.tBodies[0].append(row);
  }
  const grid=opNode('div','tactical-detail-grid');
  grid.dataset.view=state.view;grid.append(table);content.append(grid);
  const footer=opNode('div','tactical-pagination'),max=Math.max(1,Math.ceil(data.total/data.page_size));
  const prev=opButton('Previous',()=>{state.page_index--;refreshTactical();}),next=opButton('Next',()=>{state.page_index++;refreshTactical();});
  prev.disabled=state.page_index<=1;next.disabled=state.page_index>=max;
  footer.append(opNode('span','',number(data.total)+' records · Page '+state.page_index+'/'+max),prev,next);content.append(footer);
}
async function opExport(state){
  try{
    const data=await json(`/api/order-details?${opQuery(state,{...opDrillContext?.query,export:1})}`);
    const field=value=>{const raw=String(value??''),safe=typeof value==='string'&&/^\s*[=+@-]/.test(raw)?"'"+raw:raw;
      return '"'+safe.replaceAll('"','""')+'"';};
    const lines=[data.columns.map(field).join(','),...data.rows.map(row=>data.columns.map(column=>field(row[column])).join(','))];
    const url=URL.createObjectURL(new Blob(['\ufeff',lines.join('\r\n')],{type:'text/csv;charset=utf-8'})),link=opNode('a');
    link.href=url;link.download='olist-'+state.view+'.csv';link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  }catch(error){showNotice(error.message,true);}
}
