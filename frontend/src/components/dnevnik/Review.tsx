import { useDiary } from './useReview'
import { formatDate } from '../../utils'

export function Review() {
    const { selected, report, message, busy, applying, confirm, cancel,
        missing, pending, checked, setChecked, themes, selectedThemes, skipped, setSkipped,
        tasks, selectedTasks, excludedTasks, setExcludedTasks,
        removals, selectedRemovals, kept, setKept } = useDiary()
    if (!busy && !message && !report) return null
    const count = selected.reduce((total, change) => total + change.cells.length, 0)
    const columns = selected.filter(item => item.graph === null && !item.cells.length).length
    const ready = selected.length + pending.length + selectedThemes.length + selectedRemovals.length + selectedTasks.length > 0
    const choices = missing.length + themes.length + removals.length + tasks.length
    const status = [missing.length && `Занятий — ${pending.length}`, themes.length && `Тем — ${selectedThemes.length}`,
        columns && `Граф — ${columns}`, count && `Отметок — ${count}`,
        selectedRemovals.length && `Удалить граф — ${selectedRemovals.length}`].filter(Boolean).join(' · ')
    function selectAll() {
        const dates = new Set(checked)
        const excluded = new Set(skipped)
        missing.forEach(item => dates.add(item.pk))
        themes.forEach(item => excluded.delete(item.lesson))
        setChecked(dates)
        setExcludedTasks(new Set())
        setSkipped(excluded)
        const keep = new Set(kept)
        removals.forEach(item => keep.delete(item.graph))
        setKept(keep)
    }
    return <section className="diary-review" aria-label="Подтверждение изменений">
        {choices > 0 && <div className="diary-dates">
            {removals.length > 0 && <strong>Удалить лишние графы</strong>}
            {removals.map(({ graph, date, label }) => <label key={`remove-${graph}`}>
                <input type="checkbox" checked={!kept.has(graph)} disabled={applying}
                    onChange={event => {
                        const next = new Set(kept)
                        if (event.target.checked) next.delete(graph)
                        else next.add(graph)
                        setKept(next)
                    }} />
                {formatDate(new Date(date))} · {label}
            </label>)}
            {missing.length > 0 && <strong>Добавить занятия</strong>}
            {missing.map(({ pk, fields }) => <label key={pk}>
                <input type="checkbox" checked={checked.has(pk)} disabled={applying}
                    onChange={event => {
                        const next = new Set(checked)
                        if (event.target.checked) next.add(pk)
                        else next.delete(pk)
                        setChecked(next)
                    }} />
                {formatDate(fields.date)}{fields.theme && ` · ${fields.theme}`}
            </label>)}
            {tasks.length > 0 && <strong>Домашние задания · ручные правки сохраняются</strong>}
            {tasks.map(({ token, date, text, names, before }) => <label key={token}>
                <input type="checkbox" checked={!excludedTasks.has(token)} disabled={applying}
                    onChange={event => {
                        const next = new Set(excludedTasks)
                        if (event.target.checked) next.delete(token)
                        else next.add(token)
                        setExcludedTasks(next)
                    }} />
                <span>{formatDate(new Date(date))} · {[before && 'Убрать служебную надпись', text, ...names].filter(Boolean).join(' · ')}</span>
            </label>)}
            {themes.length > 0 && <strong>Темы по программе</strong>}
            {themes.map(({ lesson, date, before, theme }) => <label key={lesson}>
                <input type="checkbox" checked={!skipped.has(lesson)} disabled={applying}
                    onChange={event => {
                        const next = new Set(skipped)
                        if (event.target.checked) next.delete(lesson)
                        else next.add(lesson)
                        setSkipped(next)
                    }} />
                <span>{formatDate(new Date(date))} · {before && <><del>{before}</del> → </>}{theme}</span>
            </label>)}
        </div>}
        <div className="diary-bar">
            <span role="status">{message || status || (tasks.length ? 'Домашние задания' : 'Нет изменений для этого периода.')}
                {report?.warnings?.includes('Некоторые вложения ДЗ недоступны.') && ' Некоторые вложения ДЗ недоступны.'}</span>
            {choices > 0 && <button type="button" onClick={selectAll}
                disabled={applying || pending.length + selectedThemes.length + selectedRemovals.length + selectedTasks.length === choices}>
                Отметить все изменения
            </button>}
            {ready && <button className="accept" onClick={confirm} disabled={busy || applying}>
                {applying ? 'Сохранение…' : 'Подтвердить'}
            </button>}
            <button disabled={applying} onClick={cancel}>{ready ? 'Не подтверждать' : busy ? 'Отмена' : 'Закрыть'}</button>
        </div>
    </section>
}
