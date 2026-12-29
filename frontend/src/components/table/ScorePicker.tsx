import { useEffect, useRef } from 'react'
import { scoreTone } from '../../scores'

export function ScorePicker({ name, label, date, score, close }: {
    name: string
    label: string
    date?: string
    score: string
    close: (next?: string) => void
}) {
    const ref = useRef<HTMLDialogElement>(null)
    useEffect(() => {
        ref.current?.showModal()
    }, [])

    function keys(values: string[]) {
        return <div className="score-keys">
            {values.map(mark => <button key={mark} type="button" value={mark} className={scoreTone(mark)}
                aria-pressed={mark === score} onClick={() => close(mark)}>{mark}</button>)}
        </div>
    }

    return <dialog ref={ref} className="score-picker" aria-label="Выбор оценки" onCancel={() => close()}>
        <header>
            <div><strong>{name}</strong><div>{date} · {label}</div></div>
            <button type="button" onClick={() => close()}>Отмена</button>
        </header>
        {keys(['1', '2', '3', '4', '5'])}
        <div>Отметка на всё занятие</div>
        {keys(['Н', 'П', 'Б', 'Д', 'О', '-'])}
        <form onSubmit={event => {
            event.preventDefault()
            close(String(new FormData(event.currentTarget).get('score')))
        }}>
            <input name="score" defaultValue={score} aria-label="Своя отметка" placeholder="Другая"
                autoComplete="off" onFocus={event => event.currentTarget.select()} />
            <button type="submit">Готово</button>
            <button type="button" disabled={!score} onClick={() => close('')}>Очистить</button>
        </form>
    </dialog>
}
