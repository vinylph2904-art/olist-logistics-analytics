const filterCompatibility={
  overview:['purchase','customer_states'],
  delivery:['purchase','customer_states','seller_states','seller_search','category'],
  products:['purchase','customer_states','seller_states','seller_search','category'],
  customers:['purchase','customer_states','category'],
  predictions:['scoring','customer_states'],
  details:{
    delivery:['purchase','customer_states','seller_states','seller_search','category'],
    fulfillment:['purchase','customer_states','seller_states','seller_search','category'],
    customers:['purchase','customer_states','category'],
    risk:['scoring','customer_states'],
  },
};
const filterStoreKey='olist-dashboard-filters-v1';
const emptyOrderFilters={customer_states:[],seller_states:[],seller_search:'',category:'all'};
let dashboardFilterOptions,dashboardFilters,filterOptionsRequest;
const activeFilterLoads=new WeakMap();

function filterKeys(page,view){
  return page==='details'?filterCompatibility.details[view]:filterCompatibility[page];
}

function dashboardRange(role,full=false){
  const o=dashboardFilterOptions;
  if(role==='scoring'&&o.risk_period?.start)return {...o.risk_period};
  return full?{start:o.first_date,end:o.last_date}:{start:o.start,end:o.end};
}

function categoryFilterName(value){
  if(value.startsWith('group:'))return dashboardFilterOptions.category_groups.find(group=>group.key===value.slice(6))?.label||value;
  const label=categoryLabel(value);
  return label.charAt(0).toUpperCase()+label.slice(1);
}

function loadDashboardFilters(){
  return filterOptionsRequest??=json('/api/logistics-options').then(options=>{
    dashboardFilterOptions=options;
    let saved={};
    try{saved=JSON.parse(sessionStorage.getItem(filterStoreKey))||{};}catch{}
    const ranges=Object.fromEntries(['purchase','scoring'].map(role=>{
      const range=saved[role],bounds=dashboardRange(role,true);
      const valid=range&&[range.start,range.end].every(value=>{
        if(typeof value!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(value))return false;
        const date=new Date(value+'T00:00:00Z');
        return Number.isFinite(date.valueOf())&&date.toISOString().slice(0,10)===value;
      })&&
        bounds.start<=range.start&&range.start<=range.end&&range.end<=bounds.end;
      return [role,valid?range:dashboardRange(role)];
    }));
    dashboardFilters={...emptyOrderFilters,...ranges};
    for(const key of ['customer_states','seller_states']){
      if(Array.isArray(saved[key]))dashboardFilters[key]=saved[key].filter(value=>options[key].includes(value));
    }
    if(typeof saved.seller_search==='string')dashboardFilters.seller_search=saved.seller_search;
    if(options.category_groups.some(group=>'group:'+group.key===saved.category||group.categories.includes(saved.category)))
      dashboardFilters.category=saved.category;
    return options;
  }).catch(error=>{filterOptionsRequest=null;throw error;});
}

function activeDashboardFilters(page,view,snapshot){
  const keys=filterKeys(page,view);
  const role=keys[0],source=snapshot||dashboardFilters;
  const range=snapshot?{start:source.start,end:source.end}:source[role];
  const filters={...emptyOrderFilters,...range};
  for(const key of keys.slice(1))filters[key]=source[key]??emptyOrderFilters[key];
  return filters;
}

function saveDashboardFilters(page,view,changes){
  const keys=filterKeys(page,view),role=keys[0];
  for(const [key,value] of Object.entries(changes)){
    if(key==='start'||key==='end')dashboardFilters[role][key]=value;
    else if(keys.includes(key))dashboardFilters[key]=value;
  }
  try{sessionStorage.setItem(filterStoreKey,JSON.stringify(dashboardFilters));}catch{}
}

function clearedDashboardFilters(page,view,toDefault=false){
  return {...emptyOrderFilters,...dashboardRange(filterKeys(page,view)[0],!toDefault)};
}

function renderFilterChips(holder,page,view,filters,{remove,clear,additional=[]}){
  const chips=[],role=filterKeys(page,view)[0],range=dashboardRange(role,true);
  if(filters.start!==range.start||filters.end!==range.end){
    chips.push([role==='scoring'?'Scoring Period':'Purchase Date',filters.start+' – '+filters.end,()=>remove(range)]);
  }
  for(const [key,label] of [['customer_states','Customer State'],['seller_states','Seller State']]){
    for(const value of filters[key])chips.push([label,value,()=>remove({[key]:filters[key].filter(state=>state!==value)})]);
  }
  if(filters.seller_search)chips.push(['Seller',filters.seller_search,()=>remove({seller_search:''})]);
  if(filters.category!=='all')chips.push(['Category',categoryFilterName(filters.category),()=>remove({category:'all'})]);
  chips.push(...additional);
  holder.replaceChildren();holder.hidden=!chips.length&&page!=='predictions';
  for(const [label,value,action] of chips){
    const chip=opNode('span','filter-pill');
    const button=opButton('×',action,'filter-pill-remove');
    button.setAttribute('aria-label','Remove '+label+': '+value);
    chip.append(opNode('span','',label+': '+value),button);holder.append(chip);
  }
  if(chips.length)holder.append(opButton('Clear all',clear,'active-filters-clear'));
}

function startFilterLoading(host,kind,count){
  activeFilterLoads.get(host)?.remove();
  const skeleton=opNode('div','filter-skeleton filter-skeleton-'+kind);
  skeleton.setAttribute('aria-hidden','true');
  skeleton.style.setProperty('--skeleton-count',count);
  for(let i=0;i<count;i++)skeleton.append(opNode('span'));
  activeFilterLoads.set(host,skeleton);
  host.classList.add('filter-loading');host.setAttribute('aria-busy','true');host.append(skeleton);
  return ()=>{
    if(activeFilterLoads.get(host)!==skeleton)return;
    activeFilterLoads.delete(host);
    skeleton.remove();host.classList.remove('filter-loading');host.removeAttribute('aria-busy');
  };
}
