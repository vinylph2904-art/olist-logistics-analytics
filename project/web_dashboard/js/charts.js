function svgElement(tag, attributes = {}) {
  const node = document.createElementNS('http://www.w3.org/2000/svg', tag);
  Object.entries(attributes).forEach(([key, value]) => node.setAttribute(key, String(value)));
  return node;
}

const chartInteractions=new WeakMap();
let chartTooltip,chartTooltipOwner;

function chartMark(node,keys,series=''){
  node.dataset.chartMark=keys;
  node.dataset.chartSeries=series;
  return node;
}

function chartTarget(node,key,description,series='',mark=true){
  if(mark)chartMark(node,key,series);
  node.dataset.chartTarget=key;
  node.dataset.chartTargetSeries=series;
  node.dataset.chartDescription=description;
  node.removeAttribute('title');
  if(!node.hasAttribute('aria-label'))node.setAttribute('aria-label',description);
  if(!node.hasAttribute('tabindex')&&!node.matches('button:not(:disabled)'))node.tabIndex=0;
  return node;
}

function chartLegend(node,series,description){
  node.dataset.chartLegend=series;
  return chartTarget(node,'',description,series,false);
}

function hideChartTooltip(root){
  if(chartTooltip&&(!root||chartTooltipOwner===root)){
    chartTooltip.hidden=true;chartTooltipOwner=null;
  }
}

function positionChartTooltip(x,y){
  const width=chartTooltip.offsetWidth,height=chartTooltip.offsetHeight;
  chartTooltip.style.left=Math.max(8,Math.min(x+12,innerWidth-width-8))+'px';
  chartTooltip.style.top=Math.max(8,y+height+14<innerHeight?y+12:y-height-12)+'px';
}

function enableChartInteraction(root){
  if(chartInteractions.has(root))return;
  const state={pointer:null,focus:null,active:null};
  chartInteractions.set(root,state);
  const targetFor=node=>node instanceof Element?node.closest('[data-chart-target]'):null;
  const update=event=>{
    const target=state.pointer||state.focus;
    if(target!==state.active){
      state.active=target;
      const key=target?.dataset.chartTarget,series=target?.dataset.chartTargetSeries;
      const fromLegend=Boolean(target?.hasAttribute('data-chart-legend'));
      const relatedSeries=new Set((series||'').split(' ').filter(Boolean));
      const marks=root.querySelectorAll('[data-chart-mark]');
      if(target&&!fromLegend){
        for(const node of marks){
          if(node.dataset.chartMark.split(' ').includes(key)){
            for(const id of node.dataset.chartSeries.split(' ').filter(Boolean))relatedSeries.add(id);
          }
        }
      }
      for(const node of marks){
        const match=fromLegend?node.dataset.chartSeries.split(' ').includes(series)
          :node.dataset.chartMark.split(' ').includes(key);
        node.classList.toggle('chart-dimmed',Boolean(target&&!match));
        node.classList.toggle('chart-highlighted',Boolean(target&&match));
      }
      for(const legend of root.querySelectorAll('[data-chart-legend]')){
        const match=relatedSeries.has(legend.dataset.chartLegend);
        legend.classList.toggle('chart-dimmed',Boolean(target&&relatedSeries.size&&!match));
        legend.classList.toggle('chart-highlighted',Boolean(target&&match));
      }
    }
    if(!target){hideChartTooltip(root);return;}
    if(!chartTooltip){
      chartTooltip=opNode('div','chart-tooltip');
      chartTooltip.setAttribute('role','tooltip');
      document.body.append(chartTooltip);
    }
    chartTooltipOwner=root;
    chartTooltip.textContent=target.dataset.chartDescription;
    chartTooltip.hidden=false;
    const anchor=target.getBoundingClientRect();
    positionChartTooltip(state.pointer&&event?event.clientX:anchor.left+anchor.width/2,
      state.pointer&&event?event.clientY:anchor.bottom);
  };
  root.addEventListener('pointerover',event=>{
    if(event.pointerType==='touch')return;
    state.pointer=targetFor(event.target);
    update(event);
  });
  root.addEventListener('pointermove',event=>{
    if(state.pointer&&chartTooltipOwner===root)positionChartTooltip(event.clientX,event.clientY);
  });
  root.addEventListener('pointerout',event=>{
    if(event.pointerType==='touch')return;
    state.pointer=event.relatedTarget instanceof Node&&root.contains(event.relatedTarget)?targetFor(event.relatedTarget):null;
    update(event);
  });
  root.addEventListener('focusin',event=>{
    state.focus=event.target.matches(':focus-visible')?targetFor(event.target):null;
    update();
  });
  root.addEventListener('focusout',event=>{
    if(state.focus===targetFor(event.target)){state.focus=null;update();}
  });
  state.reset=()=>{state.focus=null;state.pointer=null;update();};
}

function addMonthTargets(svg, months, centers, step, top, bottom, details = [], onSelect = focusOverviewMonth) {
  months.forEach((month, index) => {
    const description = `${typeof month === "string" ? month : monthLabel(month)}${details[index] ? `: ${details[index]}` : ''}`;
    const target=svgElement('rect',{x:centers[index]-step/2,y:top,width:step,height:bottom-top,
      fill:'transparent',class:'chart-hit',role:'button',tabindex:0,'aria-label':description});
    chartTarget(target,'period-'+index,description,'',false);
    target.addEventListener('click',()=>onSelect(month));
    target.addEventListener('keydown',(event)=>{if(event.key==='Enter'||event.key===' '){event.preventDefault();onSelect(month);}});
    svg.append(target);
  });
}

function signed(value, suffix, digits = 1) {
  if (value === null || value === undefined) return '—';
  const sign = value > 0 ? '+' : value < 0 ? '−' : '';
  return `${sign}${decimal(Math.abs(value), digits)}${suffix}`;
}

function kpiChartMark(svg,tag,attributes,description,key=String(svg.childElementCount),visibleMark=true){
  const mark=svgElement(tag,{...attributes,tabindex:0,'aria-label':description,role:'img'});
  svg.append(chartTarget(mark,key,description,'',visibleMark));
}

function kpiDoughnut(parts,label){
  const total=parts.reduce((sum,part)=>sum+part.count,0);
  if(!total)return null;
  const chart=opNode('div','kpi-mini kpi-doughnut');
  const svg=svgElement('svg',{viewBox:'0 0 40 40',role:'group','aria-label':label});
  let offset=0;
  for(const {name,count,color} of parts){
    const share=count/total*100;
    const description=name+': '+number(count)+' ('+decimal(share,1)+'%)';
    if(count){
      kpiChartMark(svg,'circle',{cx:20,cy:20,r:14,fill:'none',stroke:color,'stroke-width':8,pathLength:100,
        'stroke-dasharray':share+' '+(100-share),'stroke-dashoffset':-offset,transform:'rotate(-90 20 20)'},description);
      offset+=share;
    }
  }
  chart.append(svg);
  return chart;
}

function kpiTrend(type,trend,key,unit,label){
  const history=trend?.points||[], grain=trend?.grain||'month';
  const values=history.map(row=>row[key]).filter(Number.isFinite);
  if(!values.length)return null;
  const svg=svgElement('svg',{viewBox:'0 0 100 44',role:'group','aria-label':label+' by purchase '+grain});
  const chart=opNode('div','kpi-mini kpi-'+type);
  const step=94/history.length, base=40, max=Math.max(...values,1);
  const x=index=>3+step*(index+.5);
  const y=value=>base-33*value/max;
  if(type==='area'){
    history.forEach((row,index)=>{
      if(!Number.isFinite(row[key]))return;
      const previous=history[index-1]?.[key],next=history[index+1]?.[key];
      const px=x(index),py=y(row[key]);
      const hasPrevious=Number.isFinite(previous),hasNext=Number.isFinite(next);
      const left=hasPrevious?px-step/2:hasNext?px:px-step*.18;
      const right=hasNext?px+step/2:hasPrevious?px:px+step*.18;
      const coordinates=`${left},${hasPrevious?(py+y(previous))/2:py} ${px},${py} ${right},${hasNext?(py+y(next))/2:py}`;
      svg.append(chartMark(svgElement('polygon',{points:`${left},${base} ${coordinates} ${right},${base}`,fill:'#d3e4fc'}),'point-'+index),
        chartMark(svgElement('polyline',{points:coordinates,fill:'none',stroke:'#2d68cb','stroke-width':1.7}),'point-'+index));
    });
  }
  history.forEach((row,index)=>{
    if(!Number.isFinite(row[key]))return;
    const value=row[key],text=unit?decimal(value,1)+unit:number(value);
    const period=grain==='week'?'Week of '+row.week:monthLabel(row.month??row.month_key);
    const description=period+': '+text;
    if(type==='column'){
      const width=Math.min(20,step*.65),height=base-y(value);
      kpiChartMark(svg,'rect',{x:x(index)-width/2,y:base-(height||2),width,height:height||2,
        fill:height?'#2d68cb':'transparent'},description);
    }else{
      svg.append(chartMark(svgElement('circle',{cx:x(index),cy:y(value),r:2.5,fill:'#2d68cb'}),'point-'+index));
      kpiChartMark(svg,'rect',{x:x(index)-step/2,y:0,width:step,height:44,fill:'transparent'},description,'point-'+index,false);
    }
  });
  chart.append(svg);
  return chart;
}

function kpiCycleHistogram(rows){
  if(!rows.length)return null;
  const chart=opNode('div','kpi-mini kpi-histogram');
  const svg=svgElement('svg',{viewBox:'0 0 100 44',role:'group','aria-label':'Fulfillment cycle time distribution'});
  const counts=new Map(rows.map(row=>[row.bin,row.orders])),max=Math.max(...counts.values());
  ['Under 7 days','7 to under 14 days','14 to under 21 days','21 to under 28 days','28 days or more'].forEach((label,index)=>{
    const orders=counts.get(index)||0,height=34*orders/max;
    kpiChartMark(svg,'rect',{x:3+index*19,y:40-Math.max(1,height),width:18.5,
      height:Math.max(1,height),fill:orders?'#2d68cb':'transparent'},label+': '+number(orders)+' orders');
  });
  chart.append(svg);
  return chart;
}

function kpiStars(score){
  if(!Number.isFinite(score))return null;
  const chart=opNode('div','kpi-stars');
  const description=decimal(score,2)+' out of 5 stars';
  chart.setAttribute('role','group');chart.setAttribute('aria-label',description);
  for(let i=0;i<5;i++){
    const star=opNode('span','kpi-star','★'),fill=opNode('span','kpi-star-fill','★');
    fill.style.clipPath=`inset(0 ${100-Math.min(1,Math.max(0,score-i))*100}% 0 0)`;
    fill.setAttribute('aria-hidden','true');star.append(fill);
    chart.append(chartTarget(star,'star-'+i,description));
  }
  return chart;
}

function kpiComparisonDisplay(comparison,period,key,unit,preferred){
  const row=opNode('p','kpi-comparison');
  const [before,after]=comparison;
  const prior=before[key],current=after[key];
  const mtd=period?.kind==='mtd';
  row.append(opNode('span','kpi-period-label',mtd?'vs. last month (MTD)':'vs. last month'));
  const description=period?[
    'Current Period: '+period.current.start+' to '+period.current.end,
    'Previous Period: '+period.previous.start+' to '+period.previous.end,
    'Comparison Method: '+(mtd?'MTD vs. PMTD':'Full-month MoM'),
    'Main KPI: Entire selected date range.',
  ]:[];
  if(period&&period.current.end!==period.reference_date)description.push('Both windows use the same number of days.');
  const change=opNode('span','kpi-comparison-value','N/A');
  if(Number.isFinite(prior)&&Number.isFinite(current)&&(unit!==''||prior!==0)){
    const delta=unit?current-prior:(current/prior-1)*100;
    const direction=Math.abs(delta)<.05?0:Math.sign(delta);
    const suffix=unit==='%'?' pp':unit||'%';
    if(direction&&preferred)change.classList.add(direction===preferred?'is-good':'is-bad');
    if(direction){
      const icon=opNode('span','',direction>0?'▲':'▼');
      icon.setAttribute('aria-label',direction>0?'Increase':'Decrease');
      change.replaceChildren(icon,' '+decimal(Math.abs(delta),1)+suffix);
    }else change.textContent='— 0';
  }else if(period)description.push('The KPI is unavailable in the reference period or the prior value is zero.');
  row.append(change);
  if(period){
    enableChartInteraction(row);
    chartTarget(row,'kpi-period',description.join('\n'),'',false);
  }else if(before.month&&after.month){
    row.title=monthLabel(after.month)+' vs '+monthLabel(before.month)+' · Same filters';
  }
  return row;
}

function dashboardKpiCard({label,value,key,unit,preferred,secondary,mini},comparison,period){
  const card=opNode('article','dashboard-kpi');
  const headline=opNode('strong','',value);
  const reading=opNode('div','kpi-reading');
  reading.append(headline);
  if(secondary||mini){
    const context=opNode('div','kpi-context');
    if(secondary){
      const detail=opNode('dl','kpi-secondary');
      detail.append(opNode('dt','',secondary.label),opNode('dd','',secondary.value));
      context.append(detail);
    }
    if(mini){enableChartInteraction(mini);context.append(mini);}
    reading.append(context);
  }
  card.append(opNode('h2','',label),reading);
  const reason=period?.reason||(period&&comparison?.[0][key]==null?'No previous-period data for this KPI with the selected filters.':null);
  if(comparison&&!reason)card.append(kpiComparisonDisplay(comparison,period,key,unit,preferred));
  else if(reason){
    enableChartInteraction(headline);
    chartTarget(headline,'kpi-comparison-unavailable',value+' · Comparison unavailable. '+reason,'',false);
  }
  return card;
}

function renderLogisticsOverview(data) {
  hideChartTooltip();
  const overview = data.logistics_overview;
  const {current} = overview;
  const monthly={grain:'month',points:overview.kpi_history};
  const cards = [
    ['otd', 'On-time Delivery Rate', '%', 1],
    ['cycle_days', 'Avg. Fulfillment Cycle Time', ' days', 1],
    ['orders', 'Total Orders', '', 0],
    ['late', 'Late Orders', '', 0],
    ['delay_days', 'Avg. Delivery Delay', ' days', 1],
  ];
  const holder = $('logisticsKpis');
  holder.replaceChildren();
  for (const [key, label, unit, digits] of cards) {
    const value=current[key]==null?'—':(digits?decimal(current[key],digits):number(current[key]))+unit;
    const preferred=key==='orders'?0:key==='otd'?1:-1;
    let mini;
    if(key==='otd')mini=kpiDoughnut([
      {name:'Early',count:current.early,color:'#268066'},
      {name:'Due Date',count:current.on_date,color:'#2d68cb'},
      {name:'Late',count:current.late,color:'#b33f60'},
    ],'Delivery outcomes among eligible orders');
    if(key==='orders')mini=kpiDoughnut([
      {name:'Delivered Orders',count:current.delivered_orders,color:'#2d68cb'},
      {name:'Other Statuses',count:current.orders-current.delivered_orders,color:'#9aaec7'},
    ],'Order status composition');
    if(key==='cycle_days')mini=kpiCycleHistogram(overview.cycle_histogram);
    if(key==='late'||key==='delay_days')mini=kpiTrend('area',monthly,key,unit,label);
    const card=dashboardKpiCard({label,value,key,unit,preferred,mini},overview.kpi_comparison,overview.kpi_period);
    if(overview.kpi_comparison?.[0][key]!=null){
      if(key==='otd')card.title='Share delivered on or before the promised date';
      if(key==='cycle_days')card.title='Complete purchase, approval, handoff and delivery timeline';
    }
    holder.append(card);
  }
  renderLogisticsTrend(overview.trend, overview.grain);
  renderLogisticsLeadTime(overview.lead_history, overview.grain);
  renderLogisticsStates(overview.states);
  renderLogisticsSeverity(current, data.filters);
}

function overviewTick(period, grain) {
  return opPeriodLabel(period,grain);
}

function renderLogisticsTrend(trend, grain) {
  const holder = $('trendChart');
  const panel=holder.closest('.logistics-panel');
  enableChartInteraction(panel);
  panel.querySelectorAll('.logistics-legend span').forEach((node,i)=>chartLegend(node,['orders','otd'][i],node.textContent));
  holder.querySelectorAll('svg').forEach(svg => opPlotObserver.unobserve(svg));
  holder.replaceChildren();
  if (!trend.length) { holder.append(logisticsEmpty('No orders match these filters.')); return; }
  opResponsivePlot(holder, 'Monthly orders and OTD', (svg, width) => {
  const left = 49, right = width - 47, top = 25, bottom = 165, height = bottom - top;
  const step = (right - left) / trend.length;
  const highest = Math.max(1, ...trend.map(row => Number(row.orders)));
  const magnitude = 10 ** Math.floor(Math.log10(highest));
  const max = Math.ceil(highest / magnitude) * magnitude;
  const centers = trend.map((_, i) => left + (i + .5) * step);
  const rates = trend.map(row => row.eligible_orders ? 1 - row.late_orders / row.eligible_orders : null);
  function label(x, y, content, anchor = 'start') {
    const node = svgElement('text', {x, y, 'text-anchor':anchor});
    node.textContent = content;
    svg.append(node);
    return node;
  }
  for (let tick = 0; tick <= 4; tick++) {
    const fraction = 1 - tick / 4, y = top + height * tick / 4;
    svg.append(svgElement('line', {x1:left,x2:right,y1:y,y2:y,class:'logistics-gridline'}));
    label(left - 7, y + 4, number(Math.round(max * fraction)), 'end');
    label(right + 7, y + 4, Math.round(100 * fraction) + '%');
  }
  label(left, 13, 'Orders');
  label(right, 13, 'OTD (%)', 'end');
  trend.forEach((row, i) => {
    const size = row.orders / max * height;
    svg.append(chartMark(svgElement('rect', {x:centers[i] - step * .28, y:bottom - size, width:step * .56,
      height:size, rx:2, class:i === trend.length - 1 ? 'order-bar is-selected' : 'order-bar'}),'period-'+i,'orders'));
    if (i % Math.ceil(trend.length / 12) === 0) {
      chartMark(label(centers[i], bottom + 21, overviewTick(row.period, grain), 'middle'),'period-'+i);
    }
  });
  rates.forEach((rate, i) => {
    if (rate === null) return;
    if (i && rates[i-1] !== null) {
      svg.append(chartMark(svgElement('line', {x1:centers[i-1], y1:bottom - rates[i-1] * height,
        x2:centers[i], y2:bottom - rate * height, class:'otd-line'}),`period-${i-1} period-${i}`,'otd'));
    }
    svg.append(chartMark(svgElement('circle', {cx:centers[i], cy:bottom - rate * height, r:3.5, class:'otd-point'}),'period-'+i,'otd'));
  });
  addMonthTargets(svg, trend.map(row => row.period), centers, step, top, bottom,
    trend.map((row, i) => `${number(row.orders)} orders · OTD ${rates[i] == null ? '—' : decimal(rates[i] * 100, 1) + '%'}`), period => focusOverviewPeriod(period, grain));
  }, 200);
}

function logisticsEmpty(message) {
  const node = document.createElement('p');
  node.className = 'logistics-empty';
  node.textContent = message;
  return node;
}

function renderLogisticsLeadTime(history, grain) {
  const holder = $('promiseChart');
  const panel=holder.closest('.logistics-panel');
  enableChartInteraction(panel);
  panel.querySelectorAll('.logistics-legend span').forEach((node,i)=>chartLegend(node,['actual','promised','buffer'][i],node.textContent));
  holder.querySelectorAll('svg').forEach(svg => opPlotObserver.unobserve(svg));
  holder.replaceChildren();
  const available = history.filter(row => row.actual_days != null);
  if (!available.length) {
    holder.append(logisticsEmpty('No actual and promised delivery dates match these filters.'));
    return;
  }
  opResponsivePlot(holder, 'Monthly actual and promised delivery lead times', (svg, width) => {
  const left = 40, right = width - 19, top = 24, bottom = 166;
  const step = (right - left) / history.length;
  const x = history.map((_, index) => left + step * (index + .5));
  const max = Math.ceil(Math.max(5, ...available.flatMap(row => [row.actual_days, row.promised_days])) / 5) * 5;
  const y = value => bottom - value / max * (bottom - top);
  function label(xValue, yValue, content, anchor = 'start') {
    const text = svgElement('text', {x:xValue, y:yValue, 'text-anchor':anchor});
    text.textContent = content;
    svg.append(text);
    return text;
  }
  label(left, 12, 'Days');
  for (let tick = 0; tick <= 4; tick++) {
    const value = max * tick / 4;
    svg.append(svgElement('line', {x1:left, x2:right, y1:y(value), y2:y(value), class:'logistics-gridline'}));
    label(left - 7, y(value) + 4, decimal(value, Number.isInteger(value) ? 0 : 1), 'end');
  }
  history.forEach((row, index) => {
    if (index % Math.ceil(history.length / 8) === 0) chartMark(label(x[index], bottom + 18, overviewTick(row.period, grain), 'middle'),'period-'+index);
    const prior = history[index - 1];
    if (!prior || prior.actual_days == null || row.actual_days == null) return;
    const points = [[x[index-1],y(prior.actual_days)],[x[index],y(row.actual_days)],
                    [x[index],y(row.promised_days)],[x[index-1],y(prior.promised_days)]];
    svg.append(chartMark(svgElement('polygon', {points:points.map(point => point.join(',')).join(' '), class:'lead-buffer'}),
      `period-${index-1} period-${index}`,'buffer'));
  });
  for (const [key, series] of [['actual_days','actual'], ['promised_days','promised']]) {
    history.forEach((row, index) => {
      if (row[key] == null) return;
      const previous = history[index - 1];
      if (previous?.[key] != null) svg.append(chartMark(svgElement('line', {x1:x[index-1], y1:y(previous[key]),
        x2:x[index], y2:y(row[key]), class:'lead-series ' + series}),`period-${index-1} period-${index}`,series));
      svg.append(chartMark(svgElement('circle', {cx:x[index], cy:y(row[key]), r:3, class:'lead-series-dot ' + series}),'period-'+index,series));
    });
  }
  addMonthTargets(svg, history.map(row => row.period), x, step, top, bottom, history.map(row =>
    row.actual_days == null ? 'No data' : `Actual ${decimal(row.actual_days, 1)} days · Promised ${decimal(row.promised_days, 1)} days · Buffer ${signed(row.promised_days - row.actual_days, ' days', 1)}`), period => focusOverviewPeriod(period, grain));
  }, 200);
}

function renderLogisticsStates(states) {
  const holder = $('overviewStateRows');
  enableChartInteraction(holder);
  chartInteractions.get(holder).reset();
  holder.replaceChildren();
  if (!states.length) { holder.append(logisticsEmpty('No late orders match these filters.')); return; }
  const ranking = overviewControls['state-ranking'].metric;
  $('stateScale').textContent = ranking === 'rate' ? 'Bar length and color: late rate' : 'Bar length: late orders · Color: late rate';
  const metric = row => ranking === 'rate' ? row.late_orders / row.eligible_orders : row.late_orders;
  const ranked = [...states].sort((a,b) => metric(b)-metric(a) || b.late_orders-a.late_orders || a.label.localeCompare(b.label));
  for (const row of ranked.slice(0, 5)) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'logistics-state';
    chartTarget(button,row.label,`${row.label}: ${number(row.late_orders)} late orders · late rate ${percent(row.late_orders, row.eligible_orders)}`);
    const name = document.createElement('strong');
    name.textContent = row.label;
    const track = document.createElement('span');
    track.className = 'logistics-state-track';
    const fill = document.createElement('i');
    fill.style.width = `${100 * metric(row) / metric(ranked[0])}%`;
    fill.style.backgroundColor = `hsl(217 72% ${82 - Math.min(1, row.late_orders / row.eligible_orders / .2) * 49}%)`;
    track.append(fill);
    const value = document.createElement('span');
    value.textContent = `${number(row.late_orders)} · ${percent(row.late_orders, row.eligible_orders)}`;
    button.append(name, track, value);
    button.addEventListener('click', () => {
      opOptions ??= overviewChoices;
      const destination = opModel('products');
      destination.overviewContext={filters:{...structuredClone(overviewData.filters),customer_states:[row.label]}};
      location.hash = 'products';
    });
    holder.append(button);
  }
}

function renderLogisticsSeverity(current, filters) {
  const holder = $('severityChart');
  enableChartInteraction(holder);
  chartInteractions.get(holder).reset();
  holder.replaceChildren();
  $('severityTitle').textContent = 'Delivery Delay Severity';
  if (!current.late) {
    holder.append(logisticsEmpty('No late orders match these filters.'));
    return;
  }
  const chart = document.createElement('div');
  chart.className = 'severity-columns';
  const maximum = Math.max(...current.severity.map(band => band.orders));
  for (const band of current.severity) {
    const column = document.createElement('button');
    column.type = 'button';
    column.className = 'severity-column';
    if (band.severe) column.classList.add('is-severe');
    column.disabled = !band.orders;
    chartTarget(column,band.key,`${band.label}: ${number(band.orders)} orders · ${percent(band.orders, current.late)} of late orders`);
    column.style.setProperty('--bar-height', `${100 * band.orders / maximum}%`);
    const track = document.createElement('span');
    track.className = 'severity-track';
    const bar = document.createElement('i');
    const count = document.createElement('strong');
    count.textContent = number(band.orders);
    bar.append(count);
    track.append(bar);
    const label = document.createElement('span');
    label.textContent = band.label;
    column.append(track, label);
    column.addEventListener('click', () => opDrill({view:'delivery',filters,dimension:'customer_state'}, `Late ${band.label}`, {band:band.key}));
    chart.append(column);
  }
  holder.append(chart);
}
