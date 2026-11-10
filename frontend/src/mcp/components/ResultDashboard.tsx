import { useEffect, useMemo, useState, type ReactNode } from 'react'
import { buildDashboardView, columnLabel, formatCellValue, type DashboardSection } from '../utils/resultDashboard'
import styles from './ResultDashboard.module.css'

interface ResultDashboardProps { result: unknown | null; toolsUsed?: string[]; isLoading?: boolean; updatedAt?: number; onRefresh?: () => void }
type SortState = { key: string; direction: 'asc' | 'desc' } | null
type Selection = { sectionId: string; rowIndex: number; row: Record<string, unknown> } | null

const Icon = ({ children, size = 20 }: { children: ReactNode; size?: number }) => <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{children}</svg>
const RefreshIcon = () => <Icon><path d="M20 7v5h-5M4 17v-5h5"/><path d="M6.1 9a7 7 0 0 1 11.5-2L20 9M4 15l2.4 2a7 7 0 0 0 11.5-2"/></Icon>
const SearchIcon = () => <Icon><circle cx="11" cy="11" r="7"/><path d="m20 20-4-4"/></Icon>
const DocumentIcon = () => <Icon><path d="M6 3h8l4 4v14H6zM14 3v5h5M9 13h6M9 17h6"/></Icon>
const UsersIcon = () => <Icon><path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8M17 11a4 4 0 0 0 0-8M22 21v-2a4 4 0 0 0-3-3.9"/></Icon>
const CheckIcon = () => <Icon><rect x="4" y="4" width="16" height="16" rx="3"/><path d="m8 12 2.5 2.5L16 9"/></Icon>
const ClockIcon = () => <Icon><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></Icon>
const ChevronIcon = ({ down = false }: { down?: boolean }) => <Icon size={14}><path d={down ? 'm7 9 5 5 5-5' : 'm7 15 5-5 5 5'}/></Icon>

const compare = (left: unknown, right: unknown) => {
  if (typeof left === 'number' && typeof right === 'number') return left - right
  return formatCellValue(left).localeCompare(formatCellValue(right), 'ru-RU', { numeric: true })
}
const searchable = (row: Record<string, unknown>) => Object.values(row).map(formatCellValue).join(' ').toLocaleLowerCase('ru-RU')
const metricIcon = (label: string) => { const value = label.toLocaleLowerCase('ru-RU'); if (value.includes('польз') || value.includes('участ')) return <UsersIcon/>; if (value.includes('выполн') || value.includes('заверш')) return <CheckIcon/>; if (value.includes('время') || value.includes('длитель')) return <ClockIcon/>; return <DocumentIcon/> }
const updatedLabel = (value?: number) => value ? new Intl.DateTimeFormat('ru-RU', { hour: '2-digit', minute: '2-digit' }).format(value) : null

function ResultTable({ section, selection, onSelect }: { section: DashboardSection; selection: Selection; onSelect: (selection: Selection) => void }) {
  const [query, setQuery] = useState('')
  const [sort, setSort] = useState<SortState>(null)
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(10)
  useEffect(() => { setQuery(''); setSort(null); setPage(1) }, [section.id])
  const rows = useMemo(() => {
    const needle = query.trim().toLocaleLowerCase('ru-RU')
    const filtered = needle ? section.rows.filter((row) => searchable(row).includes(needle)) : section.rows
    if (!sort) return filtered.map((row, originalIndex) => ({ row, originalIndex }))
    return filtered.map((row, originalIndex) => ({ row, originalIndex })).sort((a, b) => compare(a.row[sort.key], b.row[sort.key]) * (sort.direction === 'asc' ? 1 : -1))
  }, [query, section.rows, sort])
  const pageCount = Math.max(1, Math.ceil(rows.length / pageSize))
  const safePage = Math.min(page, pageCount)
  const visible = rows.slice((safePage - 1) * pageSize, safePage * pageSize)
  const toggleSort = (key: string) => { setPage(1); setSort((current) => current?.key === key ? { key, direction: current.direction === 'asc' ? 'desc' : 'asc' } : { key, direction: 'asc' }) }

  return <section className={styles.tableCard}>
    <header><div><h3>{section.title}</h3><p>{section.rows.length} записей в текущем ответе</p></div><label className={styles.search}><SearchIcon/><input value={query} onChange={(event) => { setQuery(event.target.value); setPage(1) }} placeholder="Поиск по результатам…" aria-label={`Поиск: ${section.title}`}/></label></header>
    <div className={styles.tableScroll}><table><thead><tr>{section.columns.map((column) => <th key={column}><button onClick={() => toggleSort(column)}>{columnLabel(column)}{sort?.key === column && <ChevronIcon down={sort.direction === 'desc'}/>}</button></th>)}</tr></thead><tbody>{visible.map(({ row, originalIndex }) => <tr key={`${section.id}-${originalIndex}`} tabIndex={0} aria-selected={selection?.sectionId === section.id && selection.rowIndex === originalIndex} onClick={() => onSelect({ sectionId: section.id, rowIndex: originalIndex, row })} onKeyDown={(event) => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); onSelect({ sectionId: section.id, rowIndex: originalIndex, row }) } }}>{section.columns.map((column) => <td key={column} title={formatCellValue(row[column])}>{formatCellValue(row[column])}</td>)}</tr>)}</tbody></table></div>
    {rows.length === 0 ? <div className={styles.noRows}>По вашему запросу ничего не найдено</div> : <footer><span>Показано {(safePage - 1) * pageSize + 1}–{Math.min(safePage * pageSize, rows.length)} из {rows.length}</span><label>Строк<select value={pageSize} onChange={(event) => { setPageSize(Number(event.target.value)); setPage(1) }}><option value="5">5</option><option value="10">10</option><option value="25">25</option></select></label><div><button disabled={safePage === 1} onClick={() => setPage((current) => Math.max(1, current - 1))} aria-label="Предыдущая страница">‹</button><b>{safePage} / {pageCount}</b><button disabled={safePage === pageCount} onClick={() => setPage((current) => Math.min(pageCount, current + 1))} aria-label="Следующая страница">›</button></div></footer>}
  </section>
}

export default function ResultDashboard({ result, toolsUsed = [], isLoading = false, updatedAt, onRefresh }: ResultDashboardProps) {
  const view = result === null || result === undefined ? null : buildDashboardView(result)
  const [selection, setSelection] = useState<Selection>(null)
  useEffect(() => { setSelection(null) }, [result])
  const hasContent = view !== null && (view.sections.length > 0 || view.stats.length > 0 || Boolean(view.fallbackText))

  return <div className={styles.dashboard}>
    <header className={styles.heading}><div><h2>Результаты</h2><p>{hasContent ? 'Данные последнего успешно завершённого запроса.' : 'Здесь появится результат запроса.'}</p></div><div>{updatedAt && <span>Обновлено: {updatedLabel(updatedAt)}</span>}{onRefresh && <button onClick={onRefresh} disabled={isLoading} aria-label="Повторить последний запрос"><RefreshIcon/></button>}</div></header>
    <div className={styles.content}>
      {isLoading && !hasContent && <div className={styles.skeleton}><i/><div><span/><span/><span/></div></div>}
      {isLoading && hasContent && <div className={styles.refreshing}><span/>Обновляем данные…</div>}
      {!isLoading && !hasContent && <div className={styles.empty}><DocumentIcon/><strong>Результатов пока нет</strong><p>Отправьте запрос в диалоге, чтобы получить данные из выбранного MCP-сервиса.</p></div>}
      {view && view.stats.length > 0 && <div className={styles.metrics}>{view.stats.map((stat, index) => <article key={`${stat.label}-${index}`}><span>{metricIcon(stat.label)}</span><strong>{stat.value}</strong><small>{stat.label}</small></article>)}</div>}
      {view?.sections.map((section) => <ResultTable key={section.id} section={section} selection={selection} onSelect={setSelection}/>)}
      {view && view.sections.length === 0 && view.fallbackText && <section className={styles.textResult}><h3>Ответ</h3><pre>{view.fallbackText}</pre></section>}
      {toolsUsed.length > 0 && <details className={styles.technical}><summary>Технические подробности</summary><p>Использованные инструменты</p><ul>{toolsUsed.map((tool) => <li key={tool}>{tool}</li>)}</ul></details>}
      {view && view.sections.length > 0 && <section className={styles.details}>{selection ? <><header><DocumentIcon/><div><h3>Подробности записи</h3><p>Данные выбранной строки из текущего результата</p></div></header><dl>{Object.entries(selection.row).map(([key, value]) => <div key={key}><dt>{columnLabel(key)}</dt><dd>{formatCellValue(value)}</dd></div>)}</dl></> : <div className={styles.detailEmpty}><DocumentIcon/><strong>Выберите строку в таблице</strong><p>Здесь появится подробная информация о выбранной записи.</p></div>}</section>}
    </div>
  </div>
}
