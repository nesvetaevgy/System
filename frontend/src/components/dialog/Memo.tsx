import axios from 'axios'
import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { memoDraft } from './memoDraft'
import './Memo.css'

type Draft = ReturnType<typeof memoDraft>

export function Memo({ initial, close }: { initial: Draft, close: () => void }) {
    const ref = useRef<HTMLDialogElement>(null)
    const draft = initial
    const [busy, setBusy] = useState(false)
    const [failed, setFailed] = useState(false)
    const { recipient, school, director, title, date, signature } = draft
    const [text, setText] = useState([draft.intro + ' ' + draft.body, draft.reason].filter(Boolean).join('\n'))
    useEffect(() => {
        ref.current?.showModal()
    }, [])

    async function download() {
        setBusy(true)
        setFailed(false)
        try {
            const reviewed = { recipient, school, director, title, date, signature,
                body: text.trim() }
            const response = await axios.post('/interface/memo_docx', new URLSearchParams(reviewed), {
                responseType: 'blob',
            })
            const link = document.createElement('a')
            link.href = URL.createObjectURL(response.data)
            link.download = 'Докладная — черновик.docx'
            link.click()
            window.setTimeout(() => URL.revokeObjectURL(link.href), 30000)
        } catch {
            setFailed(true)
        } finally {
            setBusy(false)
        }
    }

    const address = <><header>{recipient}<br />{school}<br />{director}</header><h2>{title}</h2></>
    const footer = <footer><span>{date}</span><span>____________　{signature}</span></footer>

    return <>
        <dialog className="memo" ref={ref} aria-label="Черновик докладной" onCancel={close}>
            <article className="memo-page">
                {address}
                <textarea rows={10} aria-label="Текст докладной" value={text}
                    onChange={event => setText(event.target.value)} />
                {footer}
            </article>
            {failed && <p role="alert">Не удалось создать файл. Повторите попытку.</p>}
            <div className="memo-actions">
                <button type="button" className="button" onClick={close}>Закрыть</button>
                <button type="button" className="button" disabled={busy} onClick={download}>Скачать DOCX</button>
                <button type="button" className="button selected" onClick={() => window.print()}>Печать</button>
            </div>
        </dialog>
        {createPortal(<article className="memo-page memo-print" aria-hidden="true">
            {address}
            <p>{text}</p>
            {footer}
        </article>, document.body)}
    </>
}
