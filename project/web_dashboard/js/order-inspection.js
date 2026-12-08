const inspectionValue=value=>value==null||value===''?'—':String(value);
const inspectionLabel=value=>value==null?'—':String(value).replaceAll('_',' ').replace(/\b\w/g,letter=>letter.toUpperCase());
let inspectionRequest=0;

const inspectionFeatures={
  purchase_month:['Purchase month','Seasonal timing at purchase'],
  purchase_day_of_week:['Purchase weekday','Day of the week the order was placed'],
  purchase_hour:['Purchase hour','Time of day the order was placed'],
  customer_state:['Customer state','Destination state'],
  promised_delivery_days:['Promised lead time','Delivery window offered at purchase',' days'],
  item_count:['Item count','Number of items to fulfill'],
  product_count:['Product count','Number of distinct products'],
  seller_count:['Seller count','Number of sellers involved'],
  item_price_total:['Merchandise value','Total item value in BRL',' BRL'],
  freight_total:['Freight charge','Total freight charge in BRL',' BRL'],
  total_weight_g:['Total item weight','Recorded weight used at scoring',' g'],
  missing_weight_items:['Items missing weight','Items without a recorded weight'],
  category_count:['Category count','Number of product categories'],
  mean_seller_distance_km:['Mean seller distance','Estimated distance from sellers to the destination',' km'],
  sellers_missing_distance:['Sellers missing distance','Sellers without a usable distance estimate'],
  same_state_seller_share:['Same-state seller share','Share of sellers in the destination state'],
};

function inspectionSection(panel,title){
  const section=opNode('section','inspection-section');
  section.append(opNode('h3','',title));
  panel.append(section);
  return section;
}

function inspectionDetails(panel,title,open=false){
  const details=opNode('details','inspection-details');
  details.open=open;
  details.append(opNode('summary','',title));
  panel.append(details);
  const body=opNode('div','inspection-details-body');
  details.append(body);
  return body;
}

function inspectionFacts(panel,entries){
  const list=opNode('dl','inspection-facts');
  for(const [label,value] of entries){
    const item=opNode('div');
    item.append(opNode('dt','',label),opNode('dd','',inspectionValue(value)));
    list.append(item);
  }
  panel.append(list);
}

function inspectionRisk(section,risk){
  if(!risk){
    section.append(opNode('p','inspection-note','No saved risk prediction is available for this order.'));
    return;
  }
  const action=opNode('p','inspection-action');
  const badge=opNode('span','inspection-zone',risk.risk_zone?opFormat('risk_zone',risk.risk_zone)+' zone':'Zone unavailable');
  badge.dataset.zone=risk.risk_zone;
  action.append(badge,opNode('strong','','Recommended action: '+opFormat('recommended_action',risk.recommended_action)));
  section.append(action);
  inspectionFacts(section,[['Risk score',opFormat('delay_score',risk.delay_score)]]);
  section.append(opNode('p','inspection-note','Historical simulation · Use the score to rank orders for review.'));
}

function inspectionDrivers(section,data){
  if(!data.explanation?.length){
    section.append(opNode('p','inspection-note',data.risk
      ?'No verified order-level contributions are available for this saved prediction.'
      :'An explanation is available only for orders with a matching saved prediction.'));
    return;
  }
  const drivers=data.explanation;
  const largest=drivers.reduce((max,driver)=>Math.max(max,Math.abs(driver.contribution)),0)||1;
  section.append(opNode('p','inspection-note','Model inputs as recorded at scoring. Negative contributions lower the model score. Positive contributions raise it. Values are in log-odds units.'));
  const render=(host,entries)=>{
    for(const driver of entries){
      const [label,meaning,unit='']=inspectionFeatures[driver.feature]||[inspectionLabel(driver.feature),'Model input'];
      const raw=driver.feature_value,numeric=Number(raw);
      let value=raw==null?'Missing at scoring':unit&&Number.isFinite(numeric)?decimal(numeric,2)+unit:raw+unit;
      if(driver.feature==='same_state_seller_share'&&driver.feature_value!=null)value=opPct(Number(driver.feature_value)*100);
      const row=opNode('div','inspection-driver'),copy=opNode('div','inspection-driver-copy');
      const feature=opNode('strong','',label+' · '+value);
      if(raw!=null)feature.title='Recorded value: '+raw;
      copy.append(feature,opNode('small','',meaning));
      const track=opNode('div','inspection-shap-track'),bar=opNode('i');
      const direction=driver.contribution<0?'negative':driver.contribution>0?'positive':'neutral';
      bar.dataset.direction=direction;
      bar.style.width=(Math.abs(driver.contribution)/largest*50)+'%';
      track.append(bar);
      row.append(copy,track,opNode('strong','inspection-shap-value',signed(driver.contribution,'',3)));
      host.append(row);
    }
  };
  const top=new Set([...drivers.filter(d=>d.contribution>0).slice(0,3),...drivers.filter(d=>d.contribution<0).slice(0,3)]);
  if(!top.size)section.append(opNode('p','inspection-note','The saved contributions are zero for this order.'));
  else render(section,drivers.filter(d=>top.has(d)));
  if(top.size<drivers.length)render(inspectionDetails(section,'All other model inputs'),drivers.filter(d=>!top.has(d)));
}

function inspectionDelivery(section,data){
  const risk=data.risk;
  const promised=risk?risk.promised_delivery_days:data.delivery.estimated_delivery_days;
  const predicted=risk?.predicted_delivery_days;
  if(!Number.isFinite(predicted)||predicted<0||!Number.isFinite(promised)||promised<0){
    inspectionFacts(section,[['Promised lead time',opDays(promised)]]);
    section.append(opNode('p','inspection-note',Number.isFinite(predicted)&&predicted<0
      ?'The saved lead-time estimate is negative and cannot be compared as a duration.'
      :'A predicted-versus-promised comparison is unavailable for this order.'));
    return;
  }
  const max=Math.max(promised,predicted,1);
  for(const [label,value] of [['Predicted lead time',predicted],['Promised lead time',promised]]){
    const row=opNode('div','inspection-duration'),track=opNode('span','inspection-duration-track'),bar=opNode('i');
    bar.style.width=100*value/max+'%';
    track.append(bar);
    row.append(opNode('span','',label),track,opNode('strong','',opDays(value)));
    section.append(row);
  }
  const excess=predicted-promised;
  const text=excess>0?opDays(excess)+' beyond the promise':excess<0?opDays(-excess)+' before the promise':'Matches the promised duration';
  section.append(opNode('p',excess>0?'inspection-excess':'inspection-note',text));
}

function inspectionContext(section,data){
  const location=(city,state)=>[city?inspectionLabel(city):null,state].filter(Boolean).join(', ');
  const sellerLocations=[...new Set(data.sellers.map(s=>location(s.seller_city,s.seller_state)).filter(Boolean))];
  const categories=[...new Set(data.items.map(item=>item.category).filter(Boolean))];
  inspectionFacts(section,[
    ['Customer location',location(data.customer.customer_city,data.customer.customer_state)],
    ['Seller locations',sellerLocations.join(' · ')],
    ['Product categories',categories.map(inspectionLabel).join(', ')],
    ['Items',number(data.summary.total_items)],
  ]);
  const f=data.fulfillment,d=data.delivery;
  const details=inspectionDetails(section,'Fulfillment milestones and item attributes');
  const timeline=opNode('ol','inspection-timeline');
  for(const [label,time,duration] of [['Purchased',d.purchase_date,null],['Approved',f.approved_at,f.approval_days],
    ['Carrier handoff',f.carrier_handoff,f.seller_preparation_days]]){
    const step=opNode('li');
    step.append(opNode('strong','',label),opNode('span','',inspectionValue(time)));
    if(duration!=null)step.append(opNode('small','',opDays(duration)+' from prior milestone'));
    timeline.append(step);
  }
  details.append(timeline);
  inspectionFacts(details,[['Earliest dispatch deadline',f.dispatch_deadline],['Dispatch status',opFormat('dispatch_on_time',f.dispatch_on_time)]]);
  const items=data.items.filter(item=>[item.weight_g,item.length_cm,item.width_cm,item.height_cm].some(value=>value!=null));
  if(items.length){
    const wrapper=opNode('div','inspection-table');
    wrapper.append(opTable(['Category','Quantity','Weight','Dimensions (L × W × H)'],
      items.map(i=>[inspectionLabel(i.category),number(i.quantity),i.weight_g==null?'—':number(i.weight_g)+' g',
        [i.length_cm,i.width_cm,i.height_cm].every(value=>value!=null)?[i.length_cm,i.width_cm,i.height_cm].join(' × ')+' cm':'—'])));
    details.append(wrapper);
  }
}

function inspectionOutcome(section,data){
  const d=data.delivery,c=data.experience;
  const history=inspectionDetails(section,'Delivery record and customer feedback',!data.risk);
  inspectionFacts(history,[['Actual lead time',opDays(d.actual_delivery_days)],['Delivered at',d.delivered_date],
    ['Delivery outcome',d.delivery_outcome?opFormat('delivery_outcome',d.delivery_outcome):inspectionLabel(d.order_status)],
    ['Delay',d.delay_days==null?'—':opDays(Math.max(0,d.delay_days))],
    ['Review score',c.review_score_mean==null?'—':decimal(c.review_score_mean,2)+' / 5']]);
  if(c.comment)history.append(opNode('p','inspection-review',c.comment));
}

function renderOrderInspection(data,panel){
  panel.replaceChildren();
  inspectionRisk(inspectionSection(panel,'Risk Assessment'),data.risk);
  inspectionDrivers(inspectionSection(panel,'Model Explanation'),data);
  inspectionDelivery(inspectionSection(panel,'Delivery Assessment'),data);
  inspectionContext(inspectionSection(panel,'Order Context'),data);
  inspectionOutcome(inspectionSection(panel,'Historical Outcome'),data);
}

async function openOrderInspection(orderId){
  const request=++inspectionRequest,drawer=$('orderInspection');
  const panel=$('inspectionPanel'),status=$('inspectionStatus');
  $('inspectionOrderId').textContent=orderId;
  status.textContent='Loading order…';status.hidden=false;panel.hidden=true;panel.replaceChildren();
  drawer.showModal();
  try{
    const data=await json('/api/order-inspection?'+new URLSearchParams({order_id:orderId}));
    if(request!==inspectionRequest||!drawer.open)return;
    renderOrderInspection(data,panel);
    status.hidden=true;panel.hidden=false;panel.scrollTop=0;
  }catch(error){if(request===inspectionRequest&&drawer.open)status.textContent=error.message;}
}
