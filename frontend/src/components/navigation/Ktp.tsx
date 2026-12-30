import { Fragment, useState } from 'react'
import { checkSession, csrfToken } from '../../session'
import { useJournal } from '../../useJournal'
import { finishEdits } from '../../utils'
import { Window98 } from '../dialog/Window98'

interface Preview {
    title: string
    version: string
    missing: string[]
    finals: string[]
    checks: string[]
    tables: PlanTable[]
}

interface PlanTable {
    groups: string[]
    rows: {
        number: string
        topic: string
        hours: string[]
        resources: string[]
        values: {
            plan: string
            fact: string
            note: string
            change?: { id: string, fact: string, note: string, verify: boolean }
        }[]
    }[]
}

function Plan({ table, busy }: { table: PlanTable, busy: boolean }) {
    const { rows, groups } = table
    const hours = ['Часы', 'КР', 'ПР'].slice(0, rows[0]?.hours.length ?? 0)
    return <div className="report-grid ktp-grid">
        <table>
            <thead>
                <tr><th rowSpan={2}>№</th><th rowSpan={2}>Тема урока</th>
                    {hours.map(h => <th key={h} rowSpan={2}>{h}</th>)}
                    {groups.map(name => <th key={name} colSpan={3}>{name}</th>)}
                    {rows[0]?.resources.map((_, i) => <th key={i} rowSpan={2}>Ресурсы</th>)}
                </tr>
                <tr>{groups.map(name => <Fragment key={name}>
                    <th>План</th><th>Факт</th><th>Примечание</th>
                </Fragment>)}</tr>
            </thead>
            <tbody>{rows.map((row, i) => <tr key={i}>
                <td>{row.number}</td><td>{row.topic}</td>
                {row.hours.map((h, j) => <td key={j}>{h}</td>)}
                {row.values.map(({ plan, fact, note, change }, j) => <Fragment key={groups[j]}>
                    <td className="ktp-plan">{plan}</td>
                    <td className={change && fact !== change.fact ? 'ktp-change' : ''}>{change?.fact ?? fact}</td>
                    <td className={change && note !== change.note ? 'ktp-change' : ''}>
                        {change?.note ?? note}
                        {change?.verify && <label className="ktp-choice">
                            <input type="checkbox" name="confirm" disabled={busy} value={change.id}
                                aria-label={`Подтверждаю ${groups[j]} №${row.number}`} />Подтверждаю
                        </label>}
                    </td>
                </Fragment>)}
                {row.resources.map((r, j) => <td key={j}>{r}</td>)}
            </tr>)}</tbody>
        </table>
    </div>
}

function Review({ title, items }: { title: string, items: string[] }) {
    return items.length ? <details open>
        <summary>{title} ({items.length})</summary>
        <ul>{items.map((item, i) => <li key={i}>{item}</li>)}</ul>
    </details> : null
}

export default function Ktp(props: {
    selectedSubjectPk: number, selectedClassPk: number, year: number, close: () => void
}) {
    const { allClasses, allSubjects } = useJournal()
    const subjects = allSubjects.filter(s => /^(информатика|математика)$/i.test(s.fields.title.trim()))
    const [subject, setSubject] = useState(props.selectedSubjectPk)
    const grade = parseInt(allClasses.find(g => g.pk === props.selectedClassPk)?.fields.title ?? '', 10)
    const [band, setBand] = useState(grade >= 10 ? '10-11' : grade >= 7 ? '7-9' : '6')
    const [preview, setPreview] = useState<Preview>()
    const [error, setError] = useState('')
    const [busy, setBusy] = useState(false)
    const course = subjects.find(s => s.pk === subject) ?? subjects[0]
    const bands = /^информатика$/i.test(course?.fields.title.trim() ?? '') ? ['6', '7-9', '10-11'] : ['6']
    const selected = bands.includes(band) ? band : '6'

    function reset() {
        setError('')
        setPreview(undefined)
    }

    async function request(body: URLSearchParams) {
        setBusy(true)
        setError('')
        try {
            await finishEdits()
            const response = await fetch('/interface/ktp', {
                method: 'POST', headers: { 'X-CSRFToken': csrfToken() }, body,
            })
            checkSession(response.status)
            if (!response.ok) {
                const data = await response.json().catch(() => ({}))
                throw new Error(data.error || 'Не удалось получить КТП.')
            }
            if (!body.has('version')) {
                setPreview(await response.json())
                return
            }
            const link = document.createElement('a')
            link.href = URL.createObjectURL(await response.blob())
            link.download = `КТП — ${course?.fields.title} — ${selected} — ${props.year}.docx`
            link.click()
            setTimeout(() => URL.revokeObjectURL(link.href), 60000)
        } catch (reason) {
            setPreview(undefined)
            setError(reason instanceof Error ? reason.message : 'Не удалось получить КТП.')
        } finally { setBusy(false) }
    }

    return <Window98 title={`КТП · ${props.year}/${props.year + 1}`} cancel={() => !busy && props.close()}>
        <form className="catalog-form performance ktp" onSubmit={event => {
            event.preventDefault()
            if (!course || busy) return
            const body = new URLSearchParams({ subject: String(course.pk), year: String(props.year), band: selected })
            if (preview && (event.nativeEvent as SubmitEvent).submitter?.getAttribute('name') === 'download') {
                body.set('version', preview.version)
                new FormData(event.currentTarget).getAll('confirm').forEach(id => body.append('confirm', String(id)))
            } else reset()
            void request(body)
        }}>
            <div className="report-scroll" tabIndex={0} role="region" aria-label="Содержимое отчёта">
                <div className="report-body">
                    <div className="report-filters">
                        <label>Предмет<select disabled={busy} value={course?.pk ?? 0}
                            onChange={e => { reset(); setSubject(Number(e.target.value)) }}>
                            {subjects.map(s => <option key={s.pk} value={s.pk}>{s.fields.title}</option>)}
                        </select></label>
                        <label>Группа классов<select disabled={busy} value={selected}
                            onChange={e => { reset(); setBand(e.target.value) }}>
                            {bands.map(b => <option key={b} value={b}>{b.replace('-', '–')} классы</option>)}
                        </select></label>
                    </div>
                    <div>С 2 сентября по сегодняшний день в пределах учебного года.</div>
                    <small role="note">
                        Рабочие программы берутся из папки „Школа / Рабочие программы“ на рабочем столе.
                        {' '}Исходные DOCX используются только для чтения; выгружается заполненная копия.
                        {' '}Для работы отчёта сохраните эту папку и файлы рабочих программ в ней.
                    </small>
                    {!course && <div>Нет подходящих предметов.</div>}
                    {error && <div role="alert">{error}</div>}
                    {preview && <>
                        <div>{preview.title} · <span className="ktp-change">Изменения</span> выделены цветом.
                            Предложения с флажком попадут в копию только после подтверждения.</div>
                        {preview.tables.map(t => <Plan key={t.groups.join()} table={t} busy={busy} />)}
                        <div className="ktp-review">
                            <Review title="Отмены без номера приказа" items={preview.missing} />
                            <Review title="Спорные итоговые" items={preview.finals} />
                            <Review title="Даты для проверки" items={preview.checks} />
                        </div>
                    </>}
                </div>
            </div>
            <footer>
                <button disabled={!course || busy}>Предпросмотр</button>
                <button name="download" disabled={!preview || busy}>Скачать DOCX</button>
            </footer>
        </form>
    </Window98>
}
