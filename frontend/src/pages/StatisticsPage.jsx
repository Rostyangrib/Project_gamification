import React, { useEffect, useMemo, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { gsap } from 'gsap';
import { API_BASE_URL, useApi } from '../api/client.js';
import { useAuth } from '../context/AuthContext.jsx';
import { buildAnalyticsQuery, trendLabelIndexes } from '../utils/hrAnalytics.js';
import TestStatisticsSection from '../components/hr/TestStatisticsSection.jsx';
import styles from '../styles/StatisticsPage.module.css';

const paths = {
  calendar:'<path d="M7 2v3M17 2v3M3 9h18M5 4h14a2 2 0 0 1 2 2v14H3V6a2 2 0 0 1 2-2Z"/>', filter:'<path d="M3 5h18M6 12h12M10 19h4"/>', download:'<path d="M12 3v12m0 0 4-4m-4 4-4-4M4 20h16"/>', users:'<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8ZM22 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75"/>', tasks:'<rect x="3" y="3" width="18" height="18" rx="3"/><path d="m8 12 2.5 2.5L16 9"/>', clock:'<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>', quality:'<path d="m12 3 2.7 5.5 6.1.9-4.4 4.3 1 6.1-5.4-2.9-5.4 2.9 1-6.1-4.4-4.3 6.1-.9Z"/>', course:'<path d="M4 5.5A3.5 3.5 0 0 1 7.5 2H20v17H7.5A3.5 3.5 0 0 0 4 22V5.5Z"/><path d="M4 19.5A3.5 3.5 0 0 1 7.5 16H20"/>', alert:'<path d="M10.3 3.7 2.8 17a2 2 0 0 0 1.8 3h14.8a2 2 0 0 0 1.8-3L13.7 3.7a2 2 0 0 0-3.4 0Z"/><path d="M12 9v4m0 3h.01"/>', info:'<circle cx="12" cy="12" r="9"/><path d="M12 11v6m0-9h.01"/>', chevron:'<path d="m9 18 6-6-6-6"/>', close:'<path d="m6 6 12 12M18 6 6 18"/>', check:'<path d="m5 12 4 4L19 6"/>', more:'<circle cx="5" cy="12" r="1" fill="currentColor"/><circle cx="12" cy="12" r="1" fill="currentColor"/><circle cx="19" cy="12" r="1" fill="currentColor"/>', retry:'<path d="M20 11a8 8 0 1 0-2.3 5.7M20 4v7h-7"/>',
};
function Icon({name,size=18}) { return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden dangerouslySetInnerHTML={{__html:paths[name]}}/>; }

const metricConfig = {
  active: {
    title:'Активные сотрудники', icon:'users', color:'#f04a2d',
    description:'Доля сотрудников, которые за выбранный период завершили задачу или учебное действие в Moodle. Каждый сотрудник учитывается один раз.',
  },
  tasks: {
    title:'Выполнение задач', icon:'tasks', color:'#5865d8',
    description:'Доля завершённых задач среди всех неотменённых задач со сроком в выбранном периоде.',
  },
  ontime: {
    title:'Выполнение в срок', icon:'clock', color:'#249e7a',
    description:'Доля завершённых задач со сроком в выбранном периоде, которые выполнили не позже срока.',
  },
  quality: {
    title:'Качество выполнения', icon:'quality', color:'#bd7a18',
    description:'Доля проверок за период, в которых задачу приняли без возврата на доработку.',
  },
  learning: {
    title:'Прогресс обучения', icon:'course', color:'#7b62c5',
    description:'Средний процент прохождения назначений Moodle за выбранный период. В расчёт входят назначения с известным прогрессом.',
  },
  attention: {
    title:'Требуют внимания', icon:'alert', color:'#d94b49',
    description:'Число сотрудников, у которых есть хотя бы один активный сигнал, например о просроченных задачах.',
  },
};
const seriesConfig = [{id:'active',label:'Активность',color:'#f04a2d'},{id:'tasks',label:'Завершение задач',color:'#5865d8'},{id:'ontime',label:'В срок',color:'#249e7a'},{id:'quality',label:'Качество',color:'#bd7a18'},{id:'learning',label:'Обучение (демо)',color:'#7b62c5',demo:true},{id:'skills',label:'Прирост навыков (демо)',color:'#0f92a5',demo:true}];
const formatNumber = (value) => value == null ? '—' : new Intl.NumberFormat('ru-RU',{maximumFractionDigits:1}).format(value);
const localDate = (value) => value ? new Intl.DateTimeFormat('ru-RU',{day:'numeric',month:'short',year:'numeric'}).format(new Date(value)) : '—';

function Delta({value}) {
  if (value == null) return <span className={styles.delta}><small>нет сравнения</small></span>;
  const good = value > 0;
  return <span className={`${styles.delta} ${value === 0 ? '' : good ? styles.positive : styles.negative}`}>{value > 0 ? '+' : ''}{formatNumber(value)} п.п.<small> к прошлому периоду</small></span>;
}
function metricDetail(id,kpi) {
  if (kpi.data_status === 'insufficient') return kpi.insufficient_reason || 'Недостаточно данных';
  if (id === 'active') return `${kpi.numerator} из ${kpi.denominator} сотрудников`;
  if (id === 'tasks') return `${kpi.completed} из ${kpi.assigned} назначенных`;
  if (id === 'ontime') return `${kpi.overdue_open} просрочено · медиана ${formatNumber(kpi.median_overdue_days)} дн.`;
  if (id === 'quality') return `${kpi.reviewed_count} проверено${kpi.average_grade != null ? ` · ${formatNumber(kpi.average_grade)}/5` : ''}`;
  if (id === 'learning') return `${kpi.assigned} назначений · ${kpi.completed} завершено`;
  return `${kpi.numerator} сотрудников из ${kpi.denominator}`;
}
function MetricCard({id,kpi,onClick}) {
  const config=metricConfig[id]; const unavailable=kpi.data_status==='insufficient';
  return <button className={styles.metricCard} type="button" onClick={onClick} style={{'--metric-color':config.color}}><span className={styles.metricIcon}><Icon name={config.icon} size={19}/></span><span className={styles.metricCopy}><span className={styles.metricTitle}>{config.title}<Icon name="info" size={14}/></span><strong>{unavailable?'—':formatNumber(kpi.value)}<small>{!unavailable && kpi.unit==='%'?'%':''}</small></strong><span className={styles.metricDetail}>{metricDetail(id,kpi)}</span></span>{kpi.data_status==='partial'&&<span className={styles.metricFooter}><span>Данные частично доступны</span></span>}</button>;
}

const chartDate = new Intl.DateTimeFormat('ru-RU', { day: 'numeric', month: 'short' });
const demoTrendLevels = {
  learning: [34, 76, 41, 62, 30, 84, 46, 58, 36, 78, 43, 69, 55],
  skills: [8, 31, 14, 27, 7, 37, 18, 29, 11, 35, 16, 32, 23],
};

function demoTrendValue(id, index, grouping) {
  const levels = demoTrendLevels[id];
  // Each five-day block has a two-day plateau followed by a three-day plateau.
  const levelIndex = grouping === 'day'
    ? Math.floor(index / 5) * 2 + (index % 5 < 2 ? 0 : 1)
    : index;
  const value = levels[levelIndex % levels.length];
  if (grouping === 'week') return value;

  const center = id === 'learning' ? 45 : 19;
  return center + (value - center) * 0.6;
}

function TrendChart({series,enabled,grouping}) {
  const W=920,H=250,L=42,T=20,PW=850,PH=185; const visible=seriesConfig.filter(item=>enabled.includes(item.id));
  const count=Math.max(series.length-1,1); const xForIndex = index => L + index * PW / count;
  const yForValue = value => T + ((100 - value) / 100) * PH;
  const point = (value, index) => `${xForIndex(index)},${yForValue(value)}`;
  return <div className={styles.chartWrap}>{series.length===0?<Empty text="Для выбранного периода нет временных рядов"/>:<svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Динамика ключевых показателей">{[0,25,50,75,100].map(v=>{const y=T+((100-v)/100)*PH;return <g key={v}><line x1={L} x2={L+PW} y1={y} y2={y} className={styles.gridLine}/><text x="5" y={y+4} className={styles.axisText}>{v}%</text></g>})}{visible.map(item=>{const segments=[];let current=[];series.forEach((row,index)=>{const value=item.demo?demoTrendValue(item.id,index,grouping):row[item.id]?.value??(item.id==='tasks'?0:null);if(value==null){if(current.length)segments.push(current);current=[]}else current.push({value,index})});if(current.length)segments.push(current);return <g key={item.id}>{segments.map((segment,i)=>segment.length===1&&item.id==='tasks'
    ? <circle key={i} cx={xForIndex(segment[0].index)} cy={yForValue(segment[0].value)} r="2.5" fill={item.color}/>
    : <polyline key={i} points={segment.map(p=>point(p.value,p.index)).join(' ')} fill="none" stroke={item.color} strokeWidth="2.5" strokeLinejoin={item.demo?'miter':'round'} strokeLinecap={item.demo?'butt':'round'}/>)}</g>})}{trendLabelIndexes(series.length,PW).map(index=>{const {start}=series[index];return <text key={start} x={L+index*PW/count} y="238" textAnchor={index===0?'start':index===series.length-1?'end':'middle'} className={styles.axisText}>{start?chartDate.format(new Date(start)):'—'}</text>})}</svg>}</div>;
}
function Empty({text}) { return <div className={styles.emptyState}><Icon name="info"/><strong>Недостаточно данных</strong><span>{text}</span></div>; }
function Loading() { return <div className={styles.loadingState}><span/><strong>Рассчитываем показатели</strong><small>Данные фильтруются на сервере</small></div>; }

function DetailDrawer({title,config,data,loading,error,onClose}) {
  useEffect(() => {
    const onKeyDown = (event) => { if (event.key === 'Escape') onClose(); };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [onClose]);
  return <div className={styles.backdrop} onMouseDown={onClose}><section className={styles.dialog} role="dialog" aria-modal="true" onMouseDown={e=>e.stopPropagation()}><header>{config&&<div className={styles.dialogIcon} style={{'--metric-color':config.color}}><Icon name={config.icon}/></div>}<div><span>Детализация показателя</span><h2>{title}</h2></div><button type="button" onClick={onClose} aria-label="Закрыть"><Icon name="close"/></button></header>{config?.description&&<p className={styles.metricDescription}>{config.description}</p>}{loading?<Loading/>:error?<Empty text={error}/>:data&&<><div className={styles.dialogValue}><strong>{data.kpi?.value==null?'—':`${formatNumber(data.kpi.value)}${data.kpi.unit==='%'?'%':''}`}</strong></div><dl className={styles.detailList}><div><dt>Период расчёта</dt><dd>{localDate(data.period?.start)} — {localDate(data.period?.end)}</dd></div><div><dt>Объём выборки</dt><dd>{data.total} объектов</dd></div><div><dt>Качество данных</dt><dd>{data.kpi?.data_status==='sufficient'?'Достаточно':data.kpi?.data_status==='partial'?'Частично':'Недостаточно'}</dd></div></dl><div className={styles.deficitList}>{data.items?.map(item=><div className={styles.deficitRow} key={`${item.type||'item'}-${item.id}`}><span>{item.name||item.title}<small>{item.department||item.status||'Объект выборки'}</small></span></div>)}</div>{!data.items?.length&&<Empty text="Объекты, сформировавшие показатель, отсутствуют"/>}</>}<footer><button type="button" className={styles.secondaryBtn} onClick={onClose}>Закрыть</button></footer></section></div>;
}

export default function StatisticsPage() {
  const api=useApi(); const {token, user}=useAuth(); const pageRef=useRef(null); const requestRef=useRef(0); const drawerReqRef=useRef(0); const flashTimerRef=useRef(null); const [params,setParams]=useSearchParams();
  const [data,setData]=useState(null),[filterOptions,setFilterOptions]=useState({departments:[],positions:[],grades:[],managers:[]}),[loading,setLoading]=useState(true),[error,setError]=useState(''),[notice,setNotice]=useState(''),[showFilters,setShowFilters]=useState(false),[enabled,setEnabled]=useState(seriesConfig.map(({id})=>id)),[drawer,setDrawer]=useState(null);
  const isAdmin = user?.role === 'admin';
  const timezone=Intl.DateTimeFormat().resolvedOptions().timeZone||'UTC';
  const filters=useMemo(()=>({date_from:params.get('date_from')||'',date_to:params.get('date_to')||'',department:params.get('department')||'',position:params.get('position')||'',grade:params.get('grade')||'',manager_id:params.get('manager_id')||'',grouping:params.get('grouping')||''}),[params]);
  const query=useMemo(()=>buildAnalyticsQuery(filters,timezone),[filters,timezone]);
  const flash=message=>{if(flashTimerRef.current)window.clearTimeout(flashTimerRef.current);setNotice(message);flashTimerRef.current=window.setTimeout(()=>setNotice(''),2600)};
  const update=(key,value)=>{const next=new URLSearchParams(params);value?next.set(key,value):next.delete(key);setParams(next,{replace:true})};
  const load=async()=>{const id=++requestRef.current;setLoading(true);setError('');try{const result=await api.get(`/hr/analytics/overview?${query}`);if(id===requestRef.current)setData(result)}catch(err){if(id===requestRef.current)setError(err.message)}finally{if(id===requestRef.current)setLoading(false)}};
  useEffect(()=>{document.title='HR-аналитика | Геймификация предприятий';if(!params.toString()){try{const saved=localStorage.getItem('hr_analytics_filters');if(saved)setParams(new URLSearchParams(saved),{replace:true})}catch{/* ignore */}}void api.get('/hr/analytics/filters').then(setFilterOptions).catch(()=>undefined);return()=>{if(flashTimerRef.current)window.clearTimeout(flashTimerRef.current)}},[]);
  useEffect(()=>{void load()},[query]);
  useEffect(()=>{if(!data||window.matchMedia('(prefers-reduced-motion: reduce)').matches)return;const ctx=gsap.context(()=>gsap.from(`.${styles.metricCard}`,{opacity:0,y:12,duration:.4,stagger:.04,ease:'power2.out'}),pageRef);return()=>ctx.revert()},[data?.meta?.calculated_at]);
  const closeDrawer=()=>{++drawerReqRef.current;setDrawer(null)};
  const openMetric=async id=>{const reqId=++drawerReqRef.current;setDrawer({type:'metric',id,loading:true});try{const result=await api.get(`/hr/analytics/kpis/${id}/details?${query}`);if(reqId===drawerReqRef.current)setDrawer({type:'metric',id,data:result})}catch(err){if(reqId===drawerReqRef.current)setDrawer({type:'metric',id,error:err.message})}};
  const openSkill=async skill=>{const reqId=++drawerReqRef.current;setDrawer({type:'skill',id:skill.id,title:skill.name,loading:true});try{const result=await api.get(`/hr/analytics/skills/${skill.id}?${query}`);if(reqId===drawerReqRef.current)setDrawer({type:'skill',id:skill.id,title:skill.name,data:{items:result.employees,total:result.employees.length,period:result.period,kpi:{data_status:result.employees.length?'sufficient':'insufficient'}}})}catch(err){if(reqId===drawerReqRef.current)setDrawer({type:'skill',id:skill.id,title:skill.name,error:err.message})}};
  const act=async(signal,action)=>{try{const body={action};if(action==='snooze')body.snoozed_until=new Date(Date.now()+7*86400000).toISOString();await api.patch(`/hr/analytics/signals/${encodeURIComponent(signal.id)}`,body);flash(action==='resolve'?'Сигнал отмечен обработанным':'Сигнал отложен на 7 дней');await load()}catch(err){flash(err.message)}};
  const exportReport=async()=>{try{const response=await fetch(`${API_BASE_URL}/hr/analytics/export?${query}`,{headers:{Authorization:`Bearer ${token}`}});if(!response.ok)throw new Error('Не удалось сформировать экспорт');const blob=await response.blob();const url=URL.createObjectURL(blob);const a=document.createElement('a');a.href=url;a.download=`hr-analytics-${new Date().toISOString().slice(0,10)}.csv`;document.body.appendChild(a);a.click();a.remove();window.setTimeout(()=>URL.revokeObjectURL(url),1000)}catch(err){flash(err.message)}};
  const meta=data?.meta;
  return <main className={styles.page} ref={pageRef}>{notice&&<div className={styles.toast}><Icon name="check" size={16}/>{notice}</div>}
    <header className={styles.pageHeader}><div><h1 className="platform-page-title">Развитие и вовлечённость команды</h1></div><div className={styles.headerActions}><button type="button" className={styles.primaryBtn} onClick={exportReport}><Icon name="download" size={16}/> Экспорт</button></div></header>
    <section className={styles.filterBar}><button type="button" className={styles.mobileFilterBtn} onClick={()=>setShowFilters(!showFilters)}><Icon name="filter"/> Фильтры</button><div className={`${styles.filterGrid} ${showFilters?styles.filterGridOpen:''}`}><label className={styles.filterField}><span>Начало периода</span><input type="date" value={filters.date_from} onChange={e=>update('date_from',e.target.value)}/></label><label className={styles.filterField}><span>Конец периода</span><input type="date" value={filters.date_to} onChange={e=>update('date_to',e.target.value)}/></label>{[['department','Подразделение','Вся организация',filterOptions.departments],['position','Должность','Все должности',filterOptions.positions],['grade','Грейд','Все грейды',filterOptions.grades]].map(([id,label,empty,options])=><label key={id} className={styles.filterField}><span>{label}</span><select value={filters[id]} onChange={e=>update(id,e.target.value)}><option value="">{empty}</option>{options.map(option=><option key={option}>{option}</option>)}</select></label>)}<label className={styles.filterField}><span>Руководитель</span><select value={filters.manager_id} onChange={e=>update('manager_id',e.target.value)}><option value="">Все руководители</option>{filterOptions.managers.map(option=><option key={option.id} value={option.id}>{option.name}</option>)}</select></label></div><div className={styles.filterMeta}><span><Icon name="calendar" size={15}/>{meta?`${localDate(meta.period.start)} — ${localDate(meta.period.end)}`:'Последние 30 дней'}</span><button type="button" onClick={()=>{localStorage.setItem('hr_analytics_filters',params.toString());flash('Набор фильтров сохранён')}}>Сохранить набор</button></div></section>
    {meta?.warnings?.map(warning=><div className={styles.sourceWarning} key={warning.source}><Icon name="alert" size={16}/><span>{warning.message}</span></div>)}
    {loading&&!data?<Loading/>:error?<div className={styles.errorState}><strong>Не удалось загрузить аналитику</strong><span>{error}</span><button type="button" className={styles.secondaryBtn} onClick={load}><Icon name="retry"/>Повторить</button></div>:data&&<>
      <section className={`${styles.metricsGrid} grid-flow-dense`}>{Object.keys(metricConfig).map(id=><MetricCard key={id} id={id} kpi={data.kpis[id]} onClick={()=>openMetric(id)}/>)}</section>
      <section className={styles.panel}><header className={styles.panelHeader}><div><h2>Динамика показателей</h2></div><div className={styles.segmented}>{[['day','Дни'],['week','Недели'],['month','Месяцы']].map(([id,label])=><button type="button" key={id} className={meta.grouping===id?styles.activeSegment:''} onClick={()=>update('grouping',id)}>{label}</button>)}</div></header><div className={styles.seriesToggle}>{seriesConfig.map(item=><button type="button" key={item.id} className={enabled.includes(item.id)?styles.seriesActive:''} onClick={()=>setEnabled(current=>current.includes(item.id)?current.filter(id=>id!==item.id):[...current,item.id])}><i style={{'--series-color':item.color}}/>{item.label}</button>)}</div><TrendChart series={data.series} enabled={enabled} grouping={meta.grouping}/></section>
      <section className={`${styles.panel} ${styles.skillsPanel}`}><header className={styles.panelHeader}><div><h2>Дефицит ключевых навыков</h2></div></header>{data.skills.length?<div className={styles.skillTable}><div className={styles.skillHead}><span>Навык</span><span>Цель</span><span>Достигли</span><span>Развивают</span><span>Дефицит</span><span>Покрытие</span><span>Изменение</span><span/></div>{data.skills.map(skill=><button type="button" className={styles.skillRow} key={skill.id} onClick={()=>openSkill(skill)}><span className={styles.skillName}>{skill.name}<small>{skill.required_count?`${skill.required_count} сотрудников в целевой группе`:skill.insufficient_reason}</small></span><span>{skill.required_level?`Уровень ${skill.required_level}`:'Не задан'}</span><span><b className={styles.goodNumber}>{skill.reached}</b></span><span>{skill.developing}</span><span><b className={styles.warnNumber}>{skill.gap}</b></span><span className={styles.coverageCell}><b>{skill.coverage==null?'—':`${formatNumber(skill.coverage)}%`}</b><i>{skill.coverage!=null&&<em style={{width:`${skill.coverage}%`}}/>}</i></span><span><Delta value={skill.coverage_change}/></span><span><Icon name="chevron" size={16}/></span></button>)}</div>:<Empty text="Ключевые навыки и целевые уровни ещё не настроены"/>}</section>
      <section className={styles.panel} aria-labelledby="attention-heading">
        <header className={styles.panelHeader}>
          <div><h2 id="attention-heading">Требуют внимания <span>{data.signals.length}</span></h2></div>
        </header>
        {data.signals.length ? (
          <div className={styles.attentionList}>
            {data.signals.map(signal => (
              <article
                className={isAdmin ? `${styles.attentionCard} ${styles.adminAttentionCard}` : styles.attentionCard}
                key={signal.id}
              >
                <div className={styles.avatar}>{signal.name?.split(' ').map(part => part[0]).join('').slice(0, 2)}</div>
                <div className={styles.person}>
                  <strong>{signal.name}</strong>
                  <span>{signal.department || 'Подразделение не указано'}</span>
                </div>
                <div className={styles.signal}>
                  <span className={['critical', 'high'].includes(signal.urgency) ? styles.highBadge : styles.mediumBadge}>
                    {signal.title}
                  </span>
                  <p>{signal.explanation}</p>
                </div>
                <div className={styles.signalValue}>
                  <strong>{signal.urgency === 'critical' ? 'Критично' : signal.urgency === 'high' ? 'Высокая' : 'Средняя'}</strong>
                  <span>{localDate(signal.occurred_at)}</span>
                </div>
                {!isAdmin && (
                  <div className={styles.recommendation}>
                    <span>Рекомендуемое действие</span>
                    <strong>{signal.recommended_action}</strong>
                  </div>
                )}
                <div className={styles.rowActions}>
                  <button type="button" className={styles.resolveBtn} onClick={() => act(signal, 'resolve')}>
                    {isAdmin ? 'Подтвердить' : 'Обработано'}
                  </button>
                  <button type="button" aria-label="Отложить сигнал" onClick={() => act(signal, 'snooze')}>
                    <Icon name="more"/>
                  </button>
                </div>
              </article>
            ))}
          </div>
        ) : (
          <div className={styles.emptyState}>
            <Icon name="check"/>
            <strong>Активных сигналов нет</strong>
            <span>Система не обнаружила объяснимых причин, требующих внимания.</span>
          </div>
        )}
      </section>
      <TestStatisticsSection />
    </>}
    {drawer&&<DetailDrawer title={drawer.title||metricConfig[drawer.id]?.title} config={metricConfig[drawer.id]} data={drawer.data} loading={drawer.loading} error={drawer.error} onClose={closeDrawer}/>} </main>;
}
